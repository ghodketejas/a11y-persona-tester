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
* ``policy_denied`` / ``scope_denied`` mean a required step was blocked by the
  persona policy or Scope Guard. That is a restriction, never a site barrier.
* ``not_observed`` means the bounded probe could not establish either.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from playwright.async_api import Page

from ..personas.schema import ActionType, AllowedKey
from .executor import TaskExecutor
from .fixtures import FixtureSite, ProbeRole
from .models import (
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
    VerifiedOutcome,
    describe_success_conditions,
)
from .planners import PlannerReport, StopReason
from .sanitize import sanitize_text

_PROBE_ELEMENT_JS = """(selector) => {
  const el = document.querySelector(selector);
  if (!el) return { exists: false, visible: false, has_text_alternative: false };
  const rect = el.getBoundingClientRect();
  const style = getComputedStyle(el);
  const visible = rect.width > 0 && rect.height > 0
    && style.visibility !== 'hidden' && style.display !== 'none';
  const text = (el.getAttribute('aria-label') || el.innerText || el.textContent || '').trim();
  return { exists: true, visible: visible, has_text_alternative: text.length > 0 };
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

    @property
    def confirmed_present(self) -> bool:
        return self.exists and self.visible


@dataclass(frozen=True)
class PageState:
    page_id: str | None = None
    form_status: str | None = None
    values: dict[str, str] = field(default_factory=dict)


class TrustedProbe:
    """Read-only access to the contained page for verification only."""

    def __init__(self, page: Page, site: FixtureSite) -> None:
        self._page = page
        self._site = site

    async def read_state(self) -> PageState:
        page_id = self._site.page_id_for_url(self._page.url)
        selectors = {
            "status": self._site.probes.get(ProbeRole.FORM_STATUS),
            "full_name": self._site.probes.get(ProbeRole.FORM_FIELD_FULL_NAME),
            "email": self._site.probes.get(ProbeRole.FORM_FIELD_EMAIL),
        }
        if selectors["status"] is None:
            return PageState(page_id=page_id)
        raw = await self._page.evaluate(_PROBE_FORM_JS, selectors)
        values = {
            key: sanitize_text(raw[key], 80)
            for key in ("full_name", "email")
            if isinstance(raw.get(key), str) and raw[key]
        }
        status = raw.get("status") if isinstance(raw.get("status"), str) else None
        return PageState(page_id=page_id, form_status=status, values=values)

    async def probe_element(self, role: ProbeRole) -> ElementProbe:
        selector = self._site.probes.get(role)
        if selector is None:
            return ElementProbe()
        raw = await self._page.evaluate(_PROBE_ELEMENT_JS, selector)
        return ElementProbe(
            exists=bool(raw.get("exists")),
            visible=bool(raw.get("visible")),
            has_text_alternative=bool(raw.get("has_text_alternative")),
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
    restrictions = (
        summarize_restrictions(executor, None) if executor is not None else RestrictionSummary()
    )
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
        return ConditionResult(kind="observed_fact", satisfied=False, detail="no value was observed")
    came_from_observation = _claim_in_permitted_observation(claim, executor)
    equals_expected = claim == condition.expected_value
    detail = (
        f"observed value equals expected: {equals_expected}; "
        f"present in permitted observation: {came_from_observation}"
    )
    return ConditionResult(
        kind="observed_fact", satisfied=equals_expected and came_from_observation, detail=detail
    )


def _claim_in_permitted_observation(claim: str, executor: TaskExecutor) -> bool:
    return any(
        item.kind == ActionType.OBSERVE_ARIA_SNAPSHOT and claim in item.text
        for item in executor.observed_texts
    )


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


def _executed_key_sequences(executor: TaskExecutor, key: AllowedKey, after: int = 0) -> list[int]:
    return [
        event.sequence for event in executor.trace
        if event.action == ActionType.KEY_PRESS.value
        and event.outcome == ExecutionOutcome.EXECUTED
        and event.parameters.get("key") == key.value
        and event.sequence > after
    ]


def _traversal_completed(executor: TaskExecutor) -> bool:
    """Focus left the document or revisited a control after real Tab presses."""
    if not _executed_key_sequences(executor, AllowedKey.TAB):
        return False
    seen: set[tuple] = set()
    for _, data in executor.focus_states:
        if data.get("is_body"):
            return True
        signature = (data.get("tag"), data.get("role"), data.get("name"))
        if signature in seen:
            return True
        seen.add(signature)
    return False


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
    if not _traversal_completed(executor):
        return None
    for name, role in _required_targets(task):
        if _focused_sequences(executor, name):
            continue
        element = await probe.probe_element(role)
        if not element.confirmed_present:
            return None
        sequences = _executed_key_sequences(executor, AllowedKey.TAB) + [
            seq for seq, _ in executor.focus_states
        ]
        return BarrierFinding(
            kind=BarrierKind.CONTROL_NOT_KEYBOARD_REACHABLE,
            evidence_sequences=tuple(sorted(sequences))[:MAX_EVIDENCE_SEQUENCES],
            probe_confirmed=True,
            detail=(
                f"Permitted Tab traversal completed without focusing '{name}', "
                "and a trusted probe confirmed the control is present and visible."
            ),
        )
    return None


async def _inoperable_barrier(task, executor, probe, initial, final) -> BarrierFinding | None:
    strategy = task.strategy
    if not isinstance(strategy, (NavigationStrategy, FormStrategy)):
        return None
    name, role = _required_targets(task)[-1]
    focused = _focused_sequences(executor, name)
    if not focused:
        return None
    enter = _executed_key_sequences(executor, AllowedKey.ENTER, after=focused[0])
    space = _executed_key_sequences(executor, AllowedKey.SPACE, after=focused[0])
    if not (enter and space):
        return None
    if final.page_id != initial.page_id or final.form_status != initial.form_status:
        return None
    element = await probe.probe_element(role)
    if not element.confirmed_present:
        return None
    return BarrierFinding(
        kind=BarrierKind.CONTROL_NOT_KEYBOARD_OPERABLE,
        evidence_sequences=tuple(sorted(focused[:1] + enter + space))[:MAX_EVIDENCE_SEQUENCES],
        probe_confirmed=True,
        detail=(
            f"'{name}' received keyboard focus and both Enter and Space were delivered, "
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
    restrictions = summarize_restrictions(executor, report)
    if executor.terminal is not None:
        return _terminal_outcome(task, executor, initial, restrictions)
    try:
        final = await probe.read_state()
        return await _outcome_from_state(task, executor, probe, initial, final, report, restrictions)
    except Exception as exc:  # noqa: BLE001 - probes must fail closed, not crash the run
        return _unavailable_outcome(task, initial, restrictions, type(exc).__name__)


async def _outcome_from_state(task, executor, probe, initial, final, report, restrictions) -> VerifiedOutcome:
    conditions = evaluate_conditions(task, initial, final, report.claimed_answer, executor)
    observed = _observed_result(initial, final, report.claimed_answer, _focus_stops(executor))
    criteria = tuple(describe_success_conditions(task))
    if restrictions.required_step_blocked_by in {"policy", "scope"}:
        return _blocked_outcome(task, restrictions, conditions, observed, criteria)
    if conditions and all(c.satisfied for c in conditions):
        return VerifiedOutcome(
            status=TerminalStatus.SUCCESS, reason_code=REASON_ALL_CONDITIONS_MET,
            summary="All success conditions were independently verified from actual browser state.",
            expected_criteria=criteria, conditions=conditions, restrictions=restrictions,
            observed=observed,
        )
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
    }
    return summaries.get(status, "The run ended before verification.")


def _safe_reason(reason: str | None) -> str:
    cleaned = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in (reason or "RUN_ENDED"))
    return cleaned.upper()[:64] or "RUN_ENDED"


def _focus_stops(executor: TaskExecutor) -> int:
    return min(200, sum(1 for _, data in executor.focus_states if not data.get("is_body")))


def _observed_result(
    initial: PageState, final: PageState, claim: str | None, focus_stops: int
) -> ObservedResult:
    return ObservedResult(
        page_id_before=initial.page_id,
        page_id_after=final.page_id,
        form_status_before=initial.form_status,
        form_status_after=final.form_status,
        recorded_values=dict(final.values),
        observed_fact=sanitize_text(claim, 120) if claim else None,
        focus_stops_observed=focus_stops,
    )


def summarize_restrictions(
    executor: TaskExecutor, report: PlannerReport | None
) -> RestrictionSummary:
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
        required_step_blocked_by=_corroborated_block(report, bool(policy), bool(scope)),
    )


def _corroborated_block(
    report: PlannerReport | None, trace_has_policy_denial: bool, trace_has_scope_denial: bool
) -> str | None:
    """A planner may say a required step was blocked; the trace must agree.

    The planner is untrusted (an AI proposer in a later checkpoint). A claimed
    block only counts when the executor's own trace holds a matching denial,
    so a planner cannot manufacture ``policy_denied``/``scope_denied``.
    """
    claimed = report.blocked_by if report is not None else None
    if claimed == "policy" and trace_has_policy_denial:
        return "policy"
    if claimed == "scope" and trace_has_scope_denial:
        return "scope"
    return None
