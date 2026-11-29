"""Trusted, independent verification of a finished run (privileged internal).

Verification reads actual browser state through fixed, reviewed probes and
compares it with the *initial* state captured before any action. It never
trusts a planner's claim of success: the planner's only contribution is the
value it *claims* to have read, which is cross-checked against the permitted
observation it came from.

Probe selectors live in ``fixtures.FixtureSite.probes`` (reviewed code). They
are not task data, never reach a planner or persona, and are never used to
authorize or perform an action.

Barrier vs. restriction vs. inconclusive:

* ``accessibility_barrier`` needs *positive* evidence: the trace shows the
  permitted action sequence ran without being blocked, and a trusted probe
  confirms the control/fact exists and is visible.
  - "not keyboard reachable" needs one unbroken, fully observed Tab cycle: every
    Tab press followed by a trusted focus reading, nothing else that can move
    focus in between, ending on a stop already recorded. Stops are identified by
    document position, never by label, so re-reading focus or two controls that
    share a name cannot fake a completed traversal.
  - "not keyboard operable" needs Enter *and* Space each delivered while trusted
    activation-time facts show the probed target itself held focus.
  The planner (later an AI proposer) chooses the sequence, so any sequence that
  does not produce this evidence ends as ``not_observed``.
* ``policy_denied`` / ``scope_denied`` mean a required step was blocked by the
  persona policy or Scope Guard. That is a restriction, never a site barrier.
  A planner's claim of a block counts only when the trace holds a denial of a
  step this task type requires, made with the task's own parameters, that the
  persona or scope leaves no permitted way around (see ``_corroborated_block``).
* A verified success is decided first; no planner claim can relabel it.
* ``not_observed`` means the bounded probe could not establish either.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from playwright.async_api import Page

from ..personas.schema import ActionType, AllowedKey, CapabilitySet
from .actuator import ELEMENT_INDEX_JS, bounded_element_index
from .executor import PreflightDenial, TaskExecutor
from .fixtures import FixtureSite, ProbeRole
from .models import (
    ApprovedScope,
    BarrierFinding,
    BarrierKind,
    ConditionResult,
    ExecutionOutcome,
    FormConfirmationCondition,
    FormFieldKey,
    FormStrategy,
    NavigationStrategy,
    ObservedFactCondition,
    ObservedResult,
    PageTransitionCondition,
    RestrictionSummary,
    RetrievalStrategy,
    TaskDefinition,
    TaskType,
    TerminalStatus,
    TraceEvent,
    VerifiedOutcome,
    describe_success_conditions,
)
from .observations import extract_labeled_value
from .planners import PlannerReport, StopReason
from .sanitize import sanitize_text
from .scope_guard import (
    SCOPE_ACTION_CLASS_DENIED,
    SCOPE_ACTIVATION_DENIED,
    SCOPE_NAVIGATION_DENIED,
    SCOPE_TEXT_TARGET_DENIED,
)

_PROBE_ELEMENT_JS = """(selector) => {
  const el = document.querySelector(selector);
  if (!el) return { exists: false, visible: false, has_text_alternative: false };
  const rect = el.getBoundingClientRect();
  const style = getComputedStyle(el);
  const visible = rect.width > 0 && rect.height > 0
    && style.visibility !== 'hidden' && style.display !== 'none';
  const text = (el.getAttribute('aria-label') || el.innerText || el.textContent || '').trim();
  return { exists: true, visible: visible, has_text_alternative: text.length > 0,
           element_index: """ + ELEMENT_INDEX_JS + """ };
}"""
_PROBE_FOCUS_ON_BODY_JS = """() => {
  const el = document.activeElement;
  return !el || el === document.body || el === document.documentElement;
}"""
_PROBE_FORM_JS = """(selectors) => {
  const read = (selector) => {
    const el = selector ? document.querySelector(selector) : null;
    return el ? el.value : null;
  };
  const statusEl = selectors.status ? document.querySelector(selectors.status) : null;
  return {
    status: statusEl ? (statusEl.dataset.state || null) : null,
    full_name: read(selectors.full_name),
    email: read(selectors.email),
  };
}"""
_FIELD_ROLES = {
    FormFieldKey.FULL_NAME: ProbeRole.FORM_FIELD_FULL_NAME,
    FormFieldKey.EMAIL: ProbeRole.FORM_FIELD_EMAIL,
}
MAX_EVIDENCE_SEQUENCES = 40
# Action classes without which a task of this type cannot be carried out or confirmed.
REQUIRED_ACTIONS = {
    TaskType.NAVIGATION: frozenset({
        ActionType.KEY_PRESS, ActionType.OBSERVE_FOCUS_STATE, ActionType.OBSERVE_ARIA_SNAPSHOT,
    }),
    TaskType.SYNTHETIC_FORM: frozenset({
        ActionType.KEY_PRESS, ActionType.TEXT_ENTRY, ActionType.OBSERVE_FOCUS_STATE,
        ActionType.OBSERVE_ARIA_SNAPSHOT,
    }),
    TaskType.INFORMATION_RETRIEVAL: frozenset({ActionType.OBSERVE_ARIA_SNAPSHOT}),
}
# Keys that can stand in for each other (moving focus; activating the focused control).
_INTERCHANGEABLE_KEYS = (
    frozenset({AllowedKey.TAB, AllowedKey.SHIFT_TAB}),
    frozenset({AllowedKey.ENTER, AllowedKey.SPACE}),
)
_PREFLIGHT_REASONS = frozenset({SCOPE_ACTIVATION_DENIED, SCOPE_NAVIGATION_DENIED, SCOPE_TEXT_TARGET_DENIED})
# Which control roles a refused (action, reason) pair can stand in the way of. Only roles the
# task actually needs are ever probed, so this is intersected with the task's required targets.
_PREFLIGHT_OPERATIONS = {
    (ActionType.TEXT_ENTRY, SCOPE_TEXT_TARGET_DENIED): frozenset(_FIELD_ROLES.values()),
    (ActionType.KEY_PRESS, SCOPE_ACTIVATION_DENIED): frozenset({ProbeRole.NAVIGATION_TARGET, ProbeRole.FORM_SUBMIT}),
    (ActionType.KEY_PRESS, SCOPE_NAVIGATION_DENIED): frozenset({ProbeRole.NAVIGATION_TARGET}),
}

REASON_ALL_CONDITIONS_MET = "SUCCESS_CONDITIONS_MET"
REASON_BARRIER_CONFIRMED = "BARRIER_CONFIRMED"
REASON_TARGET_NOT_REACHED_UNCONFIRMED = "TARGET_NOT_REACHED_UNCONFIRMED"
REASON_TARGET_NOT_PRESENT = "TARGET_NOT_PRESENT"
REASON_FACT_NOT_PRESENT = "FACT_NOT_PRESENT"
REASON_VALUE_MISMATCH = "OBSERVED_VALUE_MISMATCH"
REASON_ACTIVATION_UNCONFIRMED = "ACTIVATION_EFFECT_UNCONFIRMED"
REASON_PRECONDITION = "PRECONDITION_ALREADY_SATISFIED"
REASON_VERIFICATION_UNAVAILABLE = "VERIFICATION_UNAVAILABLE"
REASON_POLICY_BLOCKED = "REQUIRED_STEP_BLOCKED_BY_POLICY"
REASON_SCOPE_BLOCKED = "REQUIRED_STEP_BLOCKED_BY_SCOPE"


@dataclass(frozen=True)
class ElementProbe:
    exists: bool = False
    visible: bool = False
    has_text_alternative: bool = False
    element_index: int | None = None

    @property
    def confirmed_present(self) -> bool:
        return self.exists and self.visible


@dataclass(frozen=True)
class PageState:
    page_id: str | None = None
    form_status: str | None = None
    values: dict[str, str] = field(default_factory=dict)
    focus_on_body: bool = False


class TrustedProbe:
    """Read-only access to the contained page for verification only."""

    def __init__(self, page: Page, site: FixtureSite) -> None:
        self._page = page
        self._site = site

    async def read_state(self) -> PageState:
        page_id = self._site.page_id_for_url(self._page.url)
        focus_on_body = await self._page.evaluate(_PROBE_FOCUS_ON_BODY_JS) is True
        selectors = {
            "status": self._site.probes.get(ProbeRole.FORM_STATUS),
            "full_name": self._site.probes.get(ProbeRole.FORM_FIELD_FULL_NAME),
            "email": self._site.probes.get(ProbeRole.FORM_FIELD_EMAIL),
        }
        if selectors["status"] is None:
            return PageState(page_id=page_id, focus_on_body=focus_on_body)
        raw = await self._page.evaluate(_PROBE_FORM_JS, selectors)
        values = {
            key: sanitize_text(raw[key], 80)
            for key in ("full_name", "email")
            if isinstance(raw.get(key), str) and raw[key]
        }
        status = raw.get("status") if isinstance(raw.get("status"), str) else None
        return PageState(page_id=page_id, form_status=status, values=values,
                         focus_on_body=focus_on_body)

    async def probe_element(self, role: ProbeRole) -> ElementProbe:
        selector = self._site.probes.get(role)
        if selector is None:
            return ElementProbe()
        raw = await self._page.evaluate(_PROBE_ELEMENT_JS, selector)
        return ElementProbe(
            exists=bool(raw.get("exists")),
            visible=bool(raw.get("visible")),
            has_text_alternative=bool(raw.get("has_text_alternative")),
            element_index=bounded_element_index(raw.get("element_index")),
        )


# --- preconditions --------------------------------------------------------------


def fixture_starts_clean(task: TaskDefinition, initial: PageState) -> bool:
    """True only when the captured initial state is the required "from" state.

    A success predicate that already holds (or cannot be shown to start from
    the expected state) before any action would prove nothing about the run.
    """
    for condition in task.success_conditions:
        if isinstance(condition, PageTransitionCondition):
            if initial.page_id != condition.from_page_id:
                return False
        elif isinstance(condition, FormConfirmationCondition):
            if initial.form_status != condition.status_from:
                return False
    return True


def precondition_outcome(task: TaskDefinition, initial: PageState) -> VerifiedOutcome:
    return VerifiedOutcome(
        status=TerminalStatus.EXECUTION_ERROR,
        reason_code=REASON_PRECONDITION,
        summary=(
            "The fixture did not start in its clean initial state, so a success "
            "result would not prove a state change. Run not executed."
        ),
        expected_criteria=tuple(describe_success_conditions(task)),
        conditions=(),
        observed=_observed_result(initial, initial, None, 0),
    )


def setup_failure_outcome(
    task: TaskDefinition, status: TerminalStatus, reason: str
) -> VerifiedOutcome:
    """Outcome when privileged setup fails closed before any planner action."""
    return VerifiedOutcome(
        status=status,
        reason_code=_safe_reason(reason),
        summary=_terminal_summary(status),
        expected_criteria=tuple(describe_success_conditions(task)),
        conditions=(),
    )


def interrupted_outcome(
    task: TaskDefinition,
    executor: TaskExecutor | None,
    initial: PageState,
    status: TerminalStatus,
    reason: str,
) -> VerifiedOutcome:
    """Outcome for cancel / deadline / crash. Never success; never a barrier."""
    restrictions = summarize_restrictions(executor) if executor is not None else RestrictionSummary()
    return VerifiedOutcome(
        status=status,
        reason_code=_safe_reason(reason),
        summary=_terminal_summary(status),
        expected_criteria=tuple(describe_success_conditions(task)),
        conditions=(),
        restrictions=restrictions,
        observed=_observed_result(initial, initial, None, _focus_stops(executor) if executor else 0),
    )


# --- condition evaluation ----------------------------------------------------------


def evaluate_conditions(
    task: TaskDefinition,
    initial: PageState,
    final: PageState,
    claim: str | None,
    executor: TaskExecutor,
) -> tuple[ConditionResult, ...]:
    results = []
    for condition in task.success_conditions:
        if isinstance(condition, PageTransitionCondition):
            results.append(_evaluate_page_transition(condition, initial, final))
        elif isinstance(condition, FormConfirmationCondition):
            results.append(_evaluate_form_confirmation(condition, initial, final))
        else:
            results.append(_evaluate_observed_fact(condition, claim, executor))
    return tuple(results)


def _evaluate_page_transition(condition, initial: PageState, final: PageState) -> ConditionResult:
    satisfied = (
        initial.page_id == condition.from_page_id and final.page_id == condition.to_page_id
    )
    detail = f"page {initial.page_id or 'unknown'} -> {final.page_id or 'unknown'}"
    return ConditionResult(kind="page_transition", satisfied=satisfied, detail=detail)


def _evaluate_form_confirmation(condition, initial: PageState, final: PageState) -> ConditionResult:
    transitioned = (
        initial.form_status == condition.status_from and final.form_status == condition.status_to
    )
    values_match = all(
        final.values.get(expected.field_key.value) == expected.value
        for expected in condition.expected_values
    )
    detail = (
        f"form status {initial.form_status or 'unknown'} -> {final.form_status or 'unknown'}; "
        f"synthetic values recorded: {values_match}"
    )
    return ConditionResult(
        kind="form_confirmation", satisfied=transitioned and values_match, detail=detail
    )


def _evaluate_observed_fact(
    condition: ObservedFactCondition, claim: str | None, executor: TaskExecutor
) -> ConditionResult:
    if claim is None:
        return ConditionResult(kind="observed_fact", satisfied=False, detail="the planner reported no value")
    paired_with_label = _claim_paired_with_label(claim, condition.fact_label, executor)
    equals_expected = claim == condition.expected_value
    detail = (
        f"planner's answer equals the reviewed value: {equals_expected}; "
        f"paired with '{condition.fact_label}' in a permitted observation: {paired_with_label}"
    )
    return ConditionResult(
        kind="observed_fact", satisfied=equals_expected and paired_with_label, detail=detail
    )


def _claim_paired_with_label(claim: str, label: str, executor: TaskExecutor) -> bool:
    """The claim must be the value a permitted snapshot shows for ``label``, not text found elsewhere."""
    return claim in _labeled_values(label, executor)


def _labeled_values(label: str, executor: TaskExecutor) -> list[str]:
    """Values that permitted aria snapshots showed for ``label``, oldest first."""
    values = (
        extract_labeled_value(item.text, label)
        for item in executor.observed_texts if item.kind == ActionType.OBSERVE_ARIA_SNAPSHOT
    )
    return [value for value in values if value is not None]


def observed_fact_value(task: TaskDefinition, claim: str | None, executor: TaskExecutor) -> str | None:
    """What a permitted observation showed for the requested label, read by trusted code.

    A planner's answer is only echoed here when an observation really paired it
    with the label; otherwise the latest observed value (or nothing) is recorded.
    """
    condition = next((c for c in task.success_conditions if isinstance(c, ObservedFactCondition)), None)
    if condition is None:
        return None
    values = _labeled_values(condition.fact_label, executor)
    if claim is not None and claim in values:
        return claim
    return values[-1] if values else None


# --- barrier evidence ------------------------------------------------------------


def _required_targets(task: TaskDefinition) -> list[tuple[str, ProbeRole]]:
    strategy = task.strategy
    if isinstance(strategy, NavigationStrategy):
        return [(strategy.target_name, ProbeRole.NAVIGATION_TARGET)]
    if isinstance(strategy, FormStrategy):
        fields = [(entry.field_name, _FIELD_ROLES[entry.field_key]) for entry in strategy.entries]
        return fields + [(strategy.submit_name, ProbeRole.FORM_SUBMIT)]
    return []


def _focused_sequences(executor: TaskExecutor, name: str) -> list[int]:
    return [
        seq for seq, data in executor.focus_states
        if not data.get("is_body") and str(data.get("name", "")).casefold() == name.casefold()
    ]


_BODY = "document-body"
_FOCUS_NEUTRAL_OBSERVATIONS = frozenset({
    ActionType.OBSERVE_ARIA_SNAPSHOT.value, ActionType.OBSERVE_SCREENSHOT.value,
})


def _focus_identity(data: dict) -> object | None:
    """Document position of a focus reading (``_BODY`` for no control), else None."""
    if data.get("is_body"):
        return _BODY
    return data.get("element_index")


@dataclass(frozen=True)
class _TabCycle:
    """Stops of one unbroken, fully observed Tab cycle, and the events that show it."""

    identities: frozenset
    sequences: tuple[int, ...]


def _completed_tab_cycle(executor: TaskExecutor, initial: PageState) -> _TabCycle | None:
    """The first Tab cycle the trace proves, or None when the evidence is insufficient.

    A chain starts at a known focus position (the trusted initial reading, or a
    focus observation) and grows by exactly one executed Tab followed by one
    trusted focus reading. Two Tabs without a reading (an unseen stop), any other
    interaction (it may move focus or change the page) or a reading without a
    document position breaks the chain. A viewport change keeps the position but
    restarts the chain, because layout can change the Tab order. The cycle is
    complete when a reading returns to a position already in the chain.
    """
    readings = dict(executor.focus_states)
    chain: list[tuple[object, tuple[int, ...]]] = [(_BODY, ())] if initial.focus_on_body else []
    pending_tabs: list[int] = []
    for event in executor.trace:
        if event.outcome != ExecutionOutcome.EXECUTED:
            continue
        if event.action == ActionType.KEY_PRESS.value and event.parameters.get("key") == AllowedKey.TAB.value:
            pending_tabs.append(event.sequence)
        elif event.action == ActionType.OBSERVE_FOCUS_STATE.value:
            data = readings.get(event.sequence, {})
            identity = _focus_identity(data)
            stop = (identity, (*pending_tabs, event.sequence))
            if identity is None:
                chain = []
            elif len(pending_tabs) == 1 and chain:
                if any(identity == known for known, _ in chain):
                    return _cycle_from(chain + [stop])
                chain.append(stop)
            elif not (not pending_tabs and chain and chain[-1][0] == identity):
                chain = [stop]
            pending_tabs = []
        elif event.action in _FOCUS_NEUTRAL_OBSERVATIONS:
            continue
        elif event.action == ActionType.VIEWPORT_CONFIGURE.value and not pending_tabs and chain:
            chain = [chain[-1]]
        else:
            chain, pending_tabs = [], []
    return None


def _cycle_from(chain: list[tuple[object, tuple[int, ...]]]) -> _TabCycle:
    return _TabCycle(
        identities=frozenset(identity for identity, _ in chain),
        sequences=tuple(seq for _, sequences in chain for seq in sequences),
    )


def _focused_identities(executor: TaskExecutor) -> set:
    return {_focus_identity(data) for _, data in executor.focus_states} - {None, _BODY}


async def _find_barrier(
    task: TaskDefinition,
    executor: TaskExecutor,
    probe: TrustedProbe,
    initial: PageState,
    final: PageState,
) -> BarrierFinding | None:
    for rule in task.barrier_rules:
        finder = _BARRIER_FINDERS[rule]
        finding = await finder(task, executor, probe, initial, final)
        if finding is not None:
            return finding
    return None


async def _unreachable_barrier(task, executor, probe, initial, final) -> BarrierFinding | None:
    if final.page_id != initial.page_id:
        return None
    cycle = _completed_tab_cycle(executor, initial)
    if cycle is None:
        return None
    focused_anywhere = _focused_identities(executor)
    for name, role in _required_targets(task):
        element = await probe.probe_element(role)
        reached = element.element_index is not None and (
            element.element_index in cycle.identities or element.element_index in focused_anywhere
        )
        same_name_focused = bool(_focused_sequences(executor, name))
        if reached or same_name_focused:
            continue  # reached, or a control with its name was: not a confirmed barrier
        if not element.confirmed_present or element.element_index is None:
            return None
        return BarrierFinding(
            kind=BarrierKind.CONTROL_NOT_KEYBOARD_REACHABLE,
            evidence_sequences=tuple(sorted(cycle.sequences))[:MAX_EVIDENCE_SEQUENCES],
            probe_confirmed=True,
            detail=(
                f"A complete, fully observed Tab cycle never focused '{name}', "
                "and a trusted probe confirmed the control is present and visible."
            ),
        )
    return None


async def _inoperable_barrier(task, executor, probe, initial, final) -> BarrierFinding | None:
    strategy = task.strategy
    if not isinstance(strategy, (NavigationStrategy, FormStrategy)):
        return None
    if final.page_id != initial.page_id or final.form_status != initial.form_status:
        return None
    name, role = _required_targets(task)[-1]
    element = await probe.probe_element(role)
    if not element.confirmed_present or element.element_index is None:
        return None
    on_target = [
        record for record in executor.activations
        if not record.on_body and record.element_index == element.element_index
    ]
    enter = [record.sequence for record in on_target if record.key == AllowedKey.ENTER]
    space = [record.sequence for record in on_target if record.key == AllowedKey.SPACE]
    if not (enter and space):
        return None
    return BarrierFinding(
        kind=BarrierKind.CONTROL_NOT_KEYBOARD_OPERABLE,
        evidence_sequences=tuple(sorted(enter + space))[:MAX_EVIDENCE_SEQUENCES],
        probe_confirmed=True,
        detail=(
            f"'{name}' held keyboard focus when Enter and when Space were delivered, "
            "but no state change occurred; a trusted probe confirmed the control is visible."
        ),
    )


async def _missing_text_alternative_barrier(task, executor, probe, initial, final) -> BarrierFinding | None:
    strategy = task.strategy
    condition = task.success_conditions[0]
    if not isinstance(strategy, RetrievalStrategy) or not isinstance(condition, ObservedFactCondition):
        return None
    snapshots = [t for t in executor.observed_texts if t.kind == ActionType.OBSERVE_ARIA_SNAPSHOT]
    if not snapshots or any(condition.expected_value in t.text for t in snapshots):
        return None
    element = await probe.probe_element(ProbeRole.FACT_CONTAINER)
    if not element.confirmed_present or element.has_text_alternative:
        return None
    return BarrierFinding(
        kind=BarrierKind.FACT_WITHOUT_TEXT_ALTERNATIVE,
        evidence_sequences=tuple(t.sequence for t in snapshots)[:MAX_EVIDENCE_SEQUENCES],
        probe_confirmed=True,
        detail=(
            "The permitted semantic observation did not expose the fact, and a trusted "
            "probe confirmed a visible element for it without a text alternative."
        ),
    )


_BARRIER_FINDERS = {
    BarrierKind.CONTROL_NOT_KEYBOARD_REACHABLE: _unreachable_barrier,
    BarrierKind.CONTROL_NOT_KEYBOARD_OPERABLE: _inoperable_barrier,
    BarrierKind.FACT_WITHOUT_TEXT_ALTERNATIVE: _missing_text_alternative_barrier,
}


# --- final outcome -----------------------------------------------------------------


async def verify_run(
    *,
    task: TaskDefinition,
    executor: TaskExecutor,
    probe: TrustedProbe,
    initial: PageState,
    report: PlannerReport,
) -> VerifiedOutcome:
    """Combine executor terminals, restrictions and trusted state into one outcome."""
    restrictions = summarize_restrictions(executor)
    if executor.terminal is not None:
        return _terminal_outcome(task, executor, initial, restrictions)
    try:
        final = await probe.read_state()
        return await _outcome_from_state(task, executor, probe, initial, final, report, restrictions)
    except Exception as exc:  # noqa: BLE001 - probes must fail closed, not crash the run
        return _unavailable_outcome(task, initial, restrictions, type(exc).__name__)


async def _outcome_from_state(task, executor, probe, initial, final, report, restrictions) -> VerifiedOutcome:
    claim = report.claimed_answer
    conditions = evaluate_conditions(task, initial, final, claim, executor)
    observed = _observed_result(initial, final, claim, _focus_stops(executor),
                                observed_fact=observed_fact_value(task, claim, executor))
    criteria = tuple(describe_success_conditions(task))
    if conditions and all(c.satisfied for c in conditions):
        return VerifiedOutcome(
            status=TerminalStatus.SUCCESS, reason_code=REASON_ALL_CONDITIONS_MET,
            summary="All success conditions were independently verified from actual browser state.",
            expected_criteria=criteria, conditions=conditions, restrictions=restrictions,
            observed=observed,
        )
    blocked_by = await _corroborated_block(task, executor, probe, report)
    if blocked_by is not None:
        restrictions = restrictions.model_copy(update={"required_step_blocked_by": blocked_by})
        return _blocked_outcome(task, restrictions, conditions, observed, criteria)
    barrier = await _find_barrier(task, executor, probe, initial, final)
    if barrier is not None:
        return VerifiedOutcome(
            status=TerminalStatus.ACCESSIBILITY_BARRIER, reason_code=REASON_BARRIER_CONFIRMED,
            summary=f"Observed accessibility barrier on this controlled fixture: {barrier.kind.value}.",
            expected_criteria=criteria, conditions=conditions, barrier=barrier,
            restrictions=restrictions, observed=observed,
        )
    reason = await _inconclusive_reason(task, probe, report, conditions)
    return VerifiedOutcome(
        status=TerminalStatus.NOT_OBSERVED, reason_code=reason,
        summary=(
            "The bounded probe did not establish success or a confirmed barrier. "
            "This is inconclusive, not a pass and not a violation."
        ),
        expected_criteria=criteria, conditions=conditions, restrictions=restrictions,
        observed=observed,
    )


def _blocked_outcome(task, restrictions, conditions, observed, criteria) -> VerifiedOutcome:
    by_policy = restrictions.required_step_blocked_by == "policy"
    return VerifiedOutcome(
        status=TerminalStatus.POLICY_DENIED if by_policy else TerminalStatus.SCOPE_DENIED,
        reason_code=REASON_POLICY_BLOCKED if by_policy else REASON_SCOPE_BLOCKED,
        summary=(
            "A required step was blocked by the persona policy; this is a restriction of "
            "the selected profile, not an observed website barrier."
            if by_policy else
            "A required step was blocked by the Scope Guard; this is a restriction of the "
            "approved scope, not an observed website barrier."
        ),
        expected_criteria=criteria, conditions=conditions, restrictions=restrictions, observed=observed,
    )


async def _inconclusive_reason(task, probe, report, conditions) -> str:
    condition = task.success_conditions[0]
    if isinstance(condition, ObservedFactCondition):
        if report.claimed_answer is not None:
            return REASON_VALUE_MISMATCH
        return REASON_FACT_NOT_PRESENT
    if report.stop_reason == StopReason.ACTIVATION_NO_EFFECT:
        return REASON_ACTIVATION_UNCONFIRMED
    for _, role in _required_targets(task):
        if not (await probe.probe_element(role)).exists:
            return REASON_TARGET_NOT_PRESENT
    return REASON_TARGET_NOT_REACHED_UNCONFIRMED


def _terminal_outcome(task, executor, initial, restrictions) -> VerifiedOutcome:
    return VerifiedOutcome(
        status=executor.terminal,
        reason_code=_safe_reason(executor.terminal_reason),
        summary=_terminal_summary(executor.terminal),
        expected_criteria=tuple(describe_success_conditions(task)),
        conditions=(),
        restrictions=restrictions,
        observed=_observed_result(initial, initial, None, _focus_stops(executor)),
    )


def _unavailable_outcome(task, initial, restrictions, error_name: str) -> VerifiedOutcome:
    return VerifiedOutcome(
        status=TerminalStatus.EXECUTION_ERROR,
        reason_code=REASON_VERIFICATION_UNAVAILABLE,
        summary=f"Trusted verification could not read the page ({sanitize_text(error_name, 40)}).",
        expected_criteria=tuple(describe_success_conditions(task)),
        conditions=(),
        restrictions=restrictions,
        observed=_observed_result(initial, initial, None, 0),
    )


def _terminal_summary(status: TerminalStatus) -> str:
    summaries = {
        TerminalStatus.SCOPE_DENIED: "A request or navigation outside the approved fixture scope was blocked; the run stopped.",
        TerminalStatus.STEP_LIMIT: "A step, interaction, observation or denied-attempt budget was exhausted.",
        TerminalStatus.TIMEOUT: "The elapsed-time or per-operation budget was exceeded.",
        TerminalStatus.EXECUTION_ERROR: "The browser or executor failed; this is not a site result.",
        TerminalStatus.CANCELLED: "The run was cancelled before it finished; partial work is not success.",
        TerminalStatus.PLANNER_ERROR: (
            "The AI planner stopped without a valid decision (provider failure, invalid output, or its "
            "call or progress budget ran out). This is not a website result."
        ),
    }
    return summaries.get(status, "The run ended before verification.")


def _safe_reason(reason: str | None) -> str:
    cleaned = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in (reason or "RUN_ENDED"))
    return cleaned.upper()[:64] or "RUN_ENDED"


def _focus_stops(executor: TaskExecutor) -> int:
    return min(200, sum(1 for _, data in executor.focus_states if not data.get("is_body")))


def _observed_result(
    initial: PageState, final: PageState, claim: str | None, focus_stops: int, *, observed_fact: str | None = None
) -> ObservedResult:
    return ObservedResult(
        page_id_before=initial.page_id,
        page_id_after=final.page_id,
        form_status_before=initial.form_status,
        form_status_after=final.form_status,
        recorded_values=dict(final.values),
        observed_fact=sanitize_text(observed_fact, 120) if observed_fact else None,
        claimed_value=sanitize_text(claim, 120) if claim else None,
        focus_stops_observed=focus_stops,
    )


def summarize_restrictions(executor: TaskExecutor) -> RestrictionSummary:
    """Denial counts from the trace. ``required_step_blocked_by`` is set only by verification."""
    policy = [e for e in executor.trace if e.outcome == ExecutionOutcome.DENIED_BY_PERSONA]
    scope = [
        e for e in executor.trace
        if e.outcome in {ExecutionOutcome.DENIED_BY_SCOPE, ExecutionOutcome.BUDGET_EXHAUSTED}
        or (e.network_denials and e.outcome == ExecutionOutcome.EXECUTED)
    ]
    return RestrictionSummary(
        policy_denials=len(policy),
        scope_denials=len(scope),
        first_policy_reason=policy[0].reason_code if policy else None,
        first_scope_reason=scope[0].reason_code if scope else None,
    )


async def _corroborated_block(
    task: TaskDefinition, executor: TaskExecutor, probe: TrustedProbe, report: PlannerReport
) -> str | None:
    """A planner may say a required step was blocked; trusted evidence must agree.

    The planner is untrusted (an AI proposer from Checkpoint 6), so it could
    provoke an unrelated denial on purpose (a screenshot for a screen-reader
    profile, a key or text outside the task) and then claim it was blocked. A
    claim counts only when the trace shows a denial of an action this task type
    requires, attempted with the task's own parameters, that cannot be avoided.
    """
    claimed = report.blocked_by
    if claimed == "policy" and _persona_blocked_required_step(task, executor):
        return "policy"
    if claimed == "scope" and await _scope_blocked_required_step(task, executor, probe):
        return "scope"
    return None


def _persona_blocked_required_step(task: TaskDefinition, executor: TaskExecutor) -> bool:
    capabilities = executor.persona_snapshot.profile.capabilities
    required = REQUIRED_ACTIONS[task.task_type]
    return any(
        _is_unavoidable_persona_denial(event, task.scope, capabilities)
        for event in executor.trace
        if event.outcome == ExecutionOutcome.DENIED_BY_PERSONA and _action_of(event) in required
    )


def _is_unavoidable_persona_denial(event: TraceEvent, scope: ApprovedScope, caps: CapabilitySet) -> bool:
    action = _action_of(event)
    if not _uses_task_parameters(event, action, scope):
        return False
    if action == ActionType.KEY_PRESS and action in caps.allowed_actions:
        return not _permitted_alternative_keys(AllowedKey(event.parameters["key"]), scope, caps)
    return True


def _uses_task_parameters(event: TraceEvent, action: ActionType | None, scope: ApprovedScope) -> bool:
    """True when the denied attempt used only what the task itself provides."""
    params = event.parameters
    if action == ActionType.KEY_PRESS:
        return set(params) == {"key"} and params["key"] in {key.value for key in scope.allowed_keys}
    if action == ActionType.TEXT_ENTRY:
        return params.get("synthetic_text") in scope.allowed_text_values
    return not params


def _permitted_alternative_keys(key: AllowedKey, scope: ApprovedScope, caps: CapabilitySet) -> set:
    group = next((keys for keys in _INTERCHANGEABLE_KEYS if key in keys), frozenset({key}))
    return {other for other in group - {key} if other in scope.allowed_keys and other in caps.allowed_keys}


async def _scope_blocked_required_step(task: TaskDefinition, executor: TaskExecutor, probe: TrustedProbe) -> bool:
    required = REQUIRED_ACTIONS[task.task_type]
    denied = [
        event for event in executor.trace
        if event.outcome == ExecutionOutcome.DENIED_BY_SCOPE and _action_of(event) in required
    ]
    if any(event.reason_code == SCOPE_ACTION_CLASS_DENIED for event in denied):
        return True  # the approved scope does not allow a class this task needs at all
    reasons_by_sequence = {event.sequence: event.reason_code for event in denied}
    candidates = [
        denial for denial in executor.preflight_denials
        if reasons_by_sequence.get(denial.sequence) in _PREFLIGHT_REASONS
    ]
    if not candidates:
        return False
    indices_by_role = await _required_target_indices_by_role(task, probe)
    return any(
        _denial_blocks_required_operation(denial, reasons_by_sequence[denial.sequence], indices_by_role)
        for denial in candidates
    )


def _denial_blocks_required_operation(
    denial: PreflightDenial, reason_code: str, indices_by_role: dict[ProbeRole, int]
) -> bool:
    """A pre-flight denial is an unavoidable restriction only if it stopped the operation the
    task needs on that very control: text entry on a field, activation of the link or submit.

    Typing into a submit button, or activating a text field, is a mistaken attempt that the
    task never required, so refusing it says nothing about whether the task could be done.
    """
    if denial.element_index is None:
        return False  # the denied control was never identified, so it cannot be matched to a role
    roles = _PREFLIGHT_OPERATIONS.get((denial.action, reason_code), frozenset())
    return any(indices_by_role.get(role) == denial.element_index for role in roles)


async def _required_target_indices_by_role(task: TaskDefinition, probe: TrustedProbe) -> dict[ProbeRole, int]:
    indices = {}
    for _, role in _required_targets(task):
        element = await probe.probe_element(role)
        if element.confirmed_present and element.element_index is not None:
            indices[role] = element.element_index
    return indices


def _action_of(event: TraceEvent) -> ActionType | None:
    try:
        return ActionType(event.action)
    except ValueError:
        return None
