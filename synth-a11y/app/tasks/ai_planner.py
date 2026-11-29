"""Checkpoint 6 AI planner adapter: observe -> plan -> validate -> execute, one step at a time.

The adapter is reviewed Python that takes the place of a deterministic planner.
It never touches the browser: each validated model decision is mapped through a
fixed table onto ``PlannerHandle.act``, so it passes the same budget, persona
policy, Scope Guard, pre-flight, containment and trace path as any other step,
and the handle stamps run id and sequence.

The model sees only a ``PlannerInput``: a whitelisted task brief (no task id,
fixture name, path, strategy recipe or expected result), the effective
permissions, remaining budgets, and bounded history built from executor results
with link targets redacted. Its stop reason and answer are claims that the
trusted verifier checks; they decide nothing on their own.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from pydantic import ValidationError

from ..agent.protocol import (
    AGENT_ACTIONS,
    MAX_HISTORY_ENTRIES,
    ActionReply,
    AriaSnapshotObservation,
    AriaSnapshotReply,
    FocusContent,
    FocusObservation,
    FocusStateReply,
    HistoryEntry,
    KeyPressReply,
    Observation,
    PermittedActions,
    PersonaBrief,
    PlannerInput,
    Progress,
    ProposedSummary,
    RunSummary,
    SampleValue,
    ScreenshotMetadata,
    ScreenshotReply,
    StopClaim,
    StopReply,
    TaskBrief,
    TextEntryReply,
    ViewportReply,
)
from ..agent.session import PlannerFailure, PlanningSession
from ..personas.schema import ActionType, AllowedKey, Provenance
from .executor import ExecutionResult
from .models import MAX_OBSERVATION_CHARS, SYNTHETIC_ORIGIN, PersonaSnapshot
from .planners import PlannerHandle, PlannerReport, PlannerTaskView, StopReason

AI_STEP_NOTE = "Proposed by the AI planner; validated before execution"
NO_PROGRESS_STEP_LIMIT = 12
IDENTICAL_REPEAT_LIMIT = 3

END_MODEL_STOP = "model_stop"
END_EXECUTOR_TERMINAL = "executor_terminal"
END_NO_PROGRESS = "no_progress"
END_INPUT_ERROR = "input_error"
PLANNER_NO_PROGRESS = "PLANNER_NO_PROGRESS"
PLANNER_INPUT_INVALID = "PLANNER_INPUT_INVALID"
MODEL_STOP = "MODEL_STOP"

# (history entries, aria snapshots kept in full), tried in order until the request fits.
_HISTORY_WINDOWS = ((MAX_HISTORY_ENTRIES, 2), (MAX_HISTORY_ENTRIES, 1), (6, 1), (6, 0))

GOALS = {
    "navigation": (
        "Reach the page named '{label}' on this site using only the permitted actions, then stop with "
        "task_completed. If it cannot be reached, stop with the stop_reason that best fits."
    ),
    "synthetic_form": (
        "Type each provided sample value into the form field whose visible label matches its field_label, "
        "then activate the form's submit control. Stop with task_completed once an observation shows the "
        "page acknowledged the request, or with the stop_reason that best fits if it cannot be done."
    ),
    "information_retrieval": (
        "Find the value this page shows for '{label}' and stop with answer_found and that exact value. "
        "If no permitted observation shows it, stop with answer_not_found."
    ),
}
PERSONA_SUMMARIES = {
    "keyboard": (
        "Keyboard-only testing profile (an approximation): permitted keys, predefined sample text, focus "
        "and accessibility-tree observations. No pointer."
    ),
    "screen_reader": (
        "Screen-reader-oriented testing profile (an approximation, not a real screen reader): keyboard "
        "interaction with accessibility-tree and focus observations. Visual-only observations are denied."
    ),
    "low_vision": (
        "Low-vision and reflow testing profile (an approximation): keyboard interaction, permitted narrow "
        "viewport widths, accessibility-tree and focus observations; screenshots stay local and are shared "
        "with the planner as metadata only."
    ),
}
CUSTOM_PROFILE_NOTE = " This is a custom profile narrowed from that base; some capabilities may be removed."

_STOP_REASONS = {
    StopClaim.TASK_COMPLETED: StopReason.COMPLETED,
    StopClaim.ANSWER_FOUND: StopReason.COMPLETED,
    StopClaim.ANSWER_NOT_FOUND: StopReason.FACT_NOT_FOUND,
    StopClaim.TARGET_NOT_FOUND: StopReason.TARGET_NOT_FOUND,
    StopClaim.ACTIVATION_NO_EFFECT: StopReason.ACTIVATION_NO_EFFECT,
    StopClaim.REQUIRED_STEP_BLOCKED: StopReason.REQUIRED_STEP_BLOCKED,
    StopClaim.CANNOT_CONTINUE: StopReason.PLANNER_LIMIT,
}
_URL_LINE = re.compile(r"^(?P<prefix>\s*-\s*/url:\s*)(?P<value>.*)$", re.MULTILINE)
SAME_PAGE_LINK = "[same-page anchor]"
SAME_SITE_LINK = "[same-site page]"
OTHER_LINK = "[other address]"


# --- what the model may know ------------------------------------------------------------------


@dataclass(frozen=True)
class AgentInputs:
    brief: TaskBrief
    persona: PersonaBrief
    permitted: PermittedActions


def build_agent_inputs(view: PlannerTaskView, persona: PersonaSnapshot) -> AgentInputs:
    """Whitelist the task and persona into model-visible data. Nothing else is copied."""
    return AgentInputs(
        brief=build_task_brief(view),
        persona=build_persona_brief(persona),
        permitted=build_permitted_actions(view, persona),
    )


def build_task_brief(view: PlannerTaskView) -> TaskBrief:
    strategy = view.strategy
    if view.task_type == "navigation":
        label = strategy.target_name
        return TaskBrief(kind="navigation", goal=GOALS["navigation"].format(label=label), destination_label=label)
    if view.task_type == "synthetic_form":
        samples = tuple(SampleValue(field_label=entry.field_name, value=entry.text) for entry in strategy.entries)
        return TaskBrief(kind="synthetic_form", goal=GOALS["synthetic_form"], sample_values=samples)
    label = strategy.fact_label
    return TaskBrief(
        kind="information_retrieval", goal=GOALS["information_retrieval"].format(label=label),
        requested_label=label,
    )


def build_persona_brief(persona: PersonaSnapshot) -> PersonaBrief:
    profile = persona.profile
    base = profile.base_profile_id.value
    custom = profile.provenance != Provenance.BUILT_IN
    summary = PERSONA_SUMMARIES[base] + (CUSTOM_PROFILE_NOTE if custom else "")
    return PersonaBrief(base_profile=base, custom_profile=custom, summary=summary)


def build_permitted_actions(view: PlannerTaskView, persona: PersonaSnapshot) -> PermittedActions:
    caps, scope = persona.profile.capabilities, view.scope
    actions = tuple(a for a in AGENT_ACTIONS if a in scope.permitted_actions and a in caps.allowed_actions)
    keys = tuple(k for k in scope.allowed_keys if k in caps.allowed_keys) if ActionType.KEY_PRESS in actions else ()
    texts = tuple(scope.allowed_text_values) if ActionType.TEXT_ENTRY in actions else ()
    widths = _effective_width_range(scope, caps) if ActionType.VIEWPORT_CONFIGURE in actions else (None, None)
    visual = "screenshot_metadata_only" if ActionType.OBSERVE_SCREENSHOT in actions else "not_permitted"
    return PermittedActions(actions=actions, keys=keys, text_values=texts, viewport_width_min=widths[0],
                            viewport_width_max=widths[1], visual_observation=visual)


def _effective_width_range(scope, caps) -> tuple[int | None, int | None]:
    if caps.viewport_width_min is None or caps.viewport_width_max is None:
        return None, None
    low = max(scope.viewport_width_min, caps.viewport_width_min)
    high = min(scope.viewport_width_max, caps.viewport_width_max)
    return (low, high) if low <= high else (None, None)


# --- observations as the model sees them --------------------------------------------------------


def redact_link_targets(snapshot: str) -> str:
    """Replace aria ``/url:`` values with a category so paths and fixture names never reach the model."""
    return _URL_LINE.sub(lambda match: match.group("prefix") + _link_category(match.group("value")), snapshot)


def _link_category(value: str) -> str:
    target = value.strip().strip("\"'")
    if target.startswith("#"):
        return SAME_PAGE_LINK
    same_site = (target.startswith("/") and not target.startswith("//")) or target.startswith(SYNTHETIC_ORIGIN + "/")
    return SAME_SITE_LINK if same_site else OTHER_LINK


def observation_view(result: ExecutionResult) -> Observation | None:
    """Model-visible form of what the executor returned (only after persona AND scope approval)."""
    if result.evidence is not None:
        return ScreenshotMetadata(captured=True, size_bytes=result.evidence.size_bytes)
    observation = result.observation
    if observation is None:
        return None
    if observation.kind == ActionType.OBSERVE_FOCUS_STATE:
        return FocusObservation(untrusted_page_content=_focus_content(observation.data))
    if observation.kind == ActionType.OBSERVE_ARIA_SNAPSHOT:
        redacted = redact_link_targets(observation.text)
        truncated = len(observation.text) >= MAX_OBSERVATION_CHARS or len(redacted) > MAX_OBSERVATION_CHARS
        return AriaSnapshotObservation(
            untrusted_page_content=redacted[:MAX_OBSERVATION_CHARS], chars=len(observation.text), truncated=truncated
        )
    return None


def _focus_content(data) -> FocusContent:
    if data.get("is_body"):
        return FocusContent(on_body=True)
    return FocusContent(
        on_body=False,
        tag=str(data.get("tag") or "")[:20],
        role=str(data.get("role") or "")[:30],
        input_type=str(data.get("input_type") or "")[:20],
        name=str(data.get("name") or "")[:120],
        disabled=data.get("disabled") is True,
    )


def proposed_summary(reply: ActionReply, sample_values: tuple[str, ...]) -> ProposedSummary:
    """Re-serialize a validated proposal. Text that is not a provided sample is kept as a length only."""
    action = ActionType(reply.action)
    if isinstance(reply, KeyPressReply):
        return ProposedSummary(action=action, key=reply.key)
    if isinstance(reply, TextEntryReply):
        if reply.text in sample_values:
            return ProposedSummary(action=action, text=reply.text)
        return ProposedSummary(action=action, text_length=len(reply.text))
    if isinstance(reply, ViewportReply):
        return ProposedSummary(action=action, viewport_width=reply.viewport_width)
    return ProposedSummary(action=action)


def act_arguments(reply: ActionReply) -> tuple[ActionType, dict]:
    """Fixed mapping from a validated reply type to executor parameters (no lookup by raw string)."""
    if isinstance(reply, KeyPressReply):
        return ActionType.KEY_PRESS, {"key": reply.key}
    if isinstance(reply, TextEntryReply):
        return ActionType.TEXT_ENTRY, {"text": reply.text}
    if isinstance(reply, ViewportReply):
        return ActionType.VIEWPORT_CONFIGURE, {"viewport_width": reply.viewport_width}
    if isinstance(reply, AriaSnapshotReply):
        return ActionType.OBSERVE_ARIA_SNAPSHOT, {}
    if isinstance(reply, FocusStateReply):
        return ActionType.OBSERVE_FOCUS_STATE, {}
    if isinstance(reply, ScreenshotReply):
        return ActionType.OBSERVE_SCREENSHOT, {}
    raise TypeError("not a validated action reply")


@dataclass(frozen=True)
class _Step:
    entry: HistoryEntry
    fingerprint: str | None


class ObservationHistory:
    """Every executed or refused step, rendered into a bounded window for each request,
    plus a cumulative summary so pruning old steps never erases progress."""

    def __init__(self, sample_values: tuple[str, ...]) -> None:
        self._samples = sample_values
        self._steps: list[_Step] = []
        self._executed_counts: dict[ActionType, int] = {}
        self._refused = 0
        self._samples_entered: list[str] = []
        self._activation_keys: list[AllowedKey] = []
        self._viewport_width: int | None = None

    def record(self, reply: ActionReply, result: ExecutionResult) -> _Step:
        observation = observation_view(result)
        entry = HistoryEntry(
            step=result.sequence,
            proposed=proposed_summary(reply, self._samples),
            outcome=result.outcome.value,
            reason_code=result.reason_code,
            observation=observation,
        )
        step = _Step(entry=entry, fingerprint=_fingerprint(observation))
        self._steps.append(step)
        self._update_summary(reply, result)
        return step

    def _update_summary(self, reply: ActionReply, result: ExecutionResult) -> None:
        if not result.executed:
            self._refused += 1
            return
        action = ActionType(reply.action)
        self._executed_counts[action] = self._executed_counts.get(action, 0) + 1
        if isinstance(reply, TextEntryReply):
            self._remember_sample(reply.text)
        elif isinstance(reply, KeyPressReply) and reply.key in (AllowedKey.ENTER, AllowedKey.SPACE):
            self._activation_keys = (self._activation_keys + [reply.key])[-10:]
        elif isinstance(reply, ViewportReply):
            self._viewport_width = reply.viewport_width

    def _remember_sample(self, text: str) -> None:
        if text in self._samples and text not in self._samples_entered:
            self._samples_entered.append(text)

    def summary(self) -> RunSummary:
        return RunSummary(
            executed_steps=sum(self._executed_counts.values()),
            refused_steps=self._refused,
            executed_counts=dict(self._executed_counts),
            samples_entered=tuple(self._samples_entered),
            activation_keys_sent=tuple(self._activation_keys),
            current_viewport_width=self._viewport_width,
        )

    def window(self, max_entries: int, full_snapshots: int) -> tuple[tuple[HistoryEntry, ...], int]:
        """The latest ``max_entries`` steps; only the newest ``full_snapshots`` aria texts are kept."""
        recent = [step.entry for step in self._steps[-max_entries:]]
        aria_positions = [index for index, entry in enumerate(recent) if _is_aria(entry)]
        keep = set(aria_positions[-full_snapshots:]) if full_snapshots else set()
        trimmed = tuple(_trimmed(entry, index in keep) for index, entry in enumerate(recent))
        return trimmed, len(self._steps) - len(recent)


def _is_aria(entry: HistoryEntry) -> bool:
    return isinstance(entry.observation, AriaSnapshotObservation)


def _trimmed(entry: HistoryEntry, keep_text: bool) -> HistoryEntry:
    if not _is_aria(entry) or keep_text:
        return entry
    observation = entry.observation.model_copy(update={"untrusted_page_content": "", "omitted_from_history": True})
    return entry.model_copy(update={"observation": observation})


def _fingerprint(observation: Observation | None) -> str | None:
    if observation is None:
        return None
    return hashlib.sha256(observation.model_dump_json().encode("utf-8")).hexdigest()


class ProgressGuard:
    """Stops a planner that repeats itself or learns nothing new for too long.

    A Tab/observe traversal keeps producing new focus readings, and typing distinct
    sample values is followed by new readings, so neither looks like a loop. Only
    identical consecutive steps, or a long stretch without any new observation,
    count as no progress.
    """

    def __init__(self, no_progress_limit: int = NO_PROGRESS_STEP_LIMIT, repeat_limit: int = IDENTICAL_REPEAT_LIMIT):
        self.no_progress_limit = no_progress_limit
        self.repeat_limit = repeat_limit
        self._seen: set[str] = set()
        self._since_new = 0
        self._last_signature: str | None = None
        self._repeats = 0

    def record(self, step: _Step) -> None:
        signature = step.entry.model_dump_json(exclude={"step"})
        self._repeats = self._repeats + 1 if signature == self._last_signature else 1
        self._last_signature = signature
        is_new = step.fingerprint is not None and step.fingerprint not in self._seen
        if is_new:
            self._seen.add(step.fingerprint)
        self._since_new = 0 if is_new else self._since_new + 1

    @property
    def stalled(self) -> bool:
        return self._repeats >= self.repeat_limit or self._since_new >= self.no_progress_limit


# --- the loop ---------------------------------------------------------------------------------------


class BudgetMeter:
    """Read-only remaining budgets for the planner input (holds the executor privately)."""

    def __init__(self, executor) -> None:
        self._executor = executor

    def seconds_remaining(self) -> float:
        return max(0.0, self._executor.limits.max_elapsed_seconds - self._executor.elapsed_seconds())

    def progress(self, remaining_calls: int) -> Progress:
        limits, counts = self._executor.limits, self._executor.counts()
        return Progress(
            next_step=counts.total_steps + 1,
            remaining_total_steps=max(0, limits.max_total_steps - counts.total_steps),
            remaining_interactions=max(0, limits.max_interactions - counts.interactions),
            remaining_observations=max(0, limits.max_observations - counts.observations),
            remaining_denied_attempts=max(0, limits.max_denied_attempts - counts.denied_attempts),
            remaining_planner_calls=max(0, remaining_calls),
            seconds_remaining=int(self.seconds_remaining()),
        )


@dataclass(frozen=True)
class AiPlanOutcome:
    report: PlannerReport
    end_reason: str
    end_reason_code: str
    stop_claim: StopClaim | None = None

    @property
    def planner_failed(self) -> bool:
        return self.end_reason not in {END_MODEL_STOP, END_EXECUTOR_TERMINAL}


class AiPlanner:
    def __init__(
        self,
        handle: PlannerHandle,
        session: PlanningSession,
        meter: BudgetMeter,
        inputs: AgentInputs,
        guard: ProgressGuard | None = None,
    ) -> None:
        self._handle = handle
        self._session = session
        self._meter = meter
        self._inputs = inputs
        self._guard = guard or ProgressGuard()
        self._history = ObservationHistory(tuple(item.value for item in inputs.brief.sample_values))
        self._last_denial_layer: str | None = None

    @property
    def guard(self) -> ProgressGuard:
        return self._guard

    async def run(self) -> AiPlanOutcome:
        while True:
            try:
                planner_input = self._planner_input()
            except ValidationError:
                return self._failure(END_INPUT_ERROR, PLANNER_INPUT_INVALID)
            try:
                decision = await self._session.next_decision(planner_input)
            except PlannerFailure as failure:
                return self._failure(failure.end_reason, failure.reason_code)
            if isinstance(decision, StopReply):
                return self._stopped(decision)
            result = await self._execute(decision)
            if result.terminal is not None:
                return AiPlanOutcome(PlannerReport(StopReason.RUN_TERMINATED), END_EXECUTOR_TERMINAL,
                                     result.reason_code)
            if self._guard.stalled:
                return self._failure(END_NO_PROGRESS, PLANNER_NO_PROGRESS)

    def _planner_input(self) -> PlannerInput:
        candidate = None
        for max_entries, full_snapshots in _HISTORY_WINDOWS:
            history, omitted = self._history.window(max_entries, full_snapshots)
            candidate = PlannerInput(
                task=self._inputs.brief,
                persona=self._inputs.persona,
                permitted=self._inputs.permitted,
                progress=self._meter.progress(self._session.remaining_calls),
                run_summary=self._history.summary(),
                history=history,
                omitted_history_steps=omitted,
            )
            if len(candidate.to_payload().encode("utf-8")) <= self._session.budget.max_request_bytes:
                return candidate
        return candidate

    async def _execute(self, decision: ActionReply) -> ExecutionResult:
        action, params = act_arguments(decision)
        result = await self._handle.act(action, rationale=AI_STEP_NOTE, **params)
        self._guard.record(self._history.record(decision, result))
        if result.blocked_by is not None:
            self._last_denial_layer = result.blocked_by
        return result

    def _stopped(self, stop: StopReply) -> AiPlanOutcome:
        claim = stop.stop_reason
        blocked_by = self._last_denial_layer if claim == StopClaim.REQUIRED_STEP_BLOCKED else None
        answer = stop.answer if self._inputs.brief.kind == "information_retrieval" else None
        report = PlannerReport(_STOP_REASONS[claim], blocked_by=blocked_by, claimed_answer=answer)
        return AiPlanOutcome(report, END_MODEL_STOP, MODEL_STOP, claim)

    @staticmethod
    def _failure(end_reason: str, reason_code: str) -> AiPlanOutcome:
        return AiPlanOutcome(PlannerReport(StopReason.PLANNER_LIMIT), end_reason, reason_code)
