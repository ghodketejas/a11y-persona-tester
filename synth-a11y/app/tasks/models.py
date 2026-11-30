"""Strict, bounded models for task definitions, execution and stored runs.

Three kinds of data are kept apart on purpose:

* ``TaskDefinition`` — reviewed, server-side, immutable catalog data
  (objective, approved scope, limits, finite success predicates).
* execution state — ``ActionProposal`` / ``TraceEvent`` / decisions produced
  while a run executes.
* observed result — ``VerifiedOutcome`` written by trusted verification.

Every model forbids unknown fields and implicit coercion. Success predicates
are a finite declarative vocabulary; no field carries code, scripts, selectors
or Python expressions.

Task-run schema 1.1 (Checkpoint 6) is additive: ``planner_mode`` and ``agent``
(bounded AI planner diagnostics). Schema 1.0 rows still load, as deterministic runs.
"""
from __future__ import annotations

import hashlib
import json
from enum import Enum
from typing import Annotated, Literal, Union

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StrictStr,
    StringConstraints,
    model_validator,
)

from ..personas.schema import (
    ActionType,
    AllowedKey,
    PersonaProfile,
    ReviewStatus,
)

TASK_SCHEMA_VERSION: Literal["1.0"] = "1.0"
TASK_RUN_SCHEMA_VERSION: Literal["1.1"] = "1.1"
LEGACY_TASK_RUN_SCHEMA_VERSION: Literal["1.0"] = "1.0"
SYNTHETIC_ORIGIN = "https://task-fixtures.invalid"

MAX_TRACE_EVENTS = 200
MAX_EVIDENCE_ITEMS = 6
MAX_TOTAL_STEPS = 60
# Catalog tasks keep the 20s default. The ceiling is 210s so a paced live
# run (12 requests/minute, 30 calls) can finish. Scope, persona policy, and
# the verifier do not change with this number.
MAX_ELAPSED_SECONDS = 210
MAX_OPERATION_TIMEOUT_SECONDS = 5.0
MAX_OBSERVATION_CHARS = 4000

# Actions the executor can actually perform. Everything else is "unsupported".
IMPLEMENTED_ACTIONS = frozenset(
    {
        ActionType.KEY_PRESS,
        ActionType.TEXT_ENTRY,
        ActionType.VIEWPORT_CONFIGURE,
        ActionType.OBSERVE_ARIA_SNAPSHOT,
        ActionType.OBSERVE_FOCUS_STATE,
        ActionType.OBSERVE_SCREENSHOT,
    }
)
INTERACTION_KINDS = frozenset(
    {ActionType.KEY_PRESS, ActionType.TEXT_ENTRY, ActionType.VIEWPORT_CONFIGURE}
)

STRICT_FROZEN = ConfigDict(extra="forbid", strict=True, frozen=True)

Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$")]
FixturePath = Annotated[
    str, StringConstraints(pattern=r"^/[a-z0-9_-]{1,40}/[a-z0-9_-]{1,40}\.html$")
]
SafeSample = Annotated[
    str, StringConstraints(pattern=r"^[A-Za-z0-9 @._+:-]{1,80}$")
]
ShortText = Annotated[StrictStr, Field(min_length=1, max_length=300)]
ReasonCode = Annotated[str, StringConstraints(pattern=r"^[A-Z0-9_]{1,64}$")]
RunId = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")]


class TaskType(str, Enum):
    NAVIGATION = "navigation"
    SYNTHETIC_FORM = "synthetic_form"
    INFORMATION_RETRIEVAL = "information_retrieval"


class FixtureVariant(str, Enum):
    ACCESSIBLE = "accessible"
    INACCESSIBLE = "inaccessible"
    MISSING_INFORMATION = "missing_information"


class TerminalStatus(str, Enum):
    SUCCESS = "success"
    ACCESSIBILITY_BARRIER = "accessibility_barrier"
    NOT_OBSERVED = "not_observed"
    POLICY_DENIED = "policy_denied"
    SCOPE_DENIED = "scope_denied"
    TIMEOUT = "timeout"
    STEP_LIMIT = "step_limit"
    EXECUTION_ERROR = "execution_error"
    CANCELLED = "cancelled"
    PLANNER_ERROR = "planner_error"  # AI runs only: the planner stopped without a valid decision


class BarrierKind(str, Enum):
    CONTROL_NOT_KEYBOARD_REACHABLE = "control_not_keyboard_reachable"
    CONTROL_NOT_KEYBOARD_OPERABLE = "control_not_keyboard_operable"
    FACT_WITHOUT_TEXT_ALTERNATIVE = "fact_without_text_alternative"


class FormFieldKey(str, Enum):
    FULL_NAME = "full_name"
    EMAIL = "email"


class ExecutionOutcome(str, Enum):
    EXECUTED = "executed"
    DENIED_BY_PERSONA = "denied_by_persona"
    DENIED_BY_SCOPE = "denied_by_scope"
    UNSUPPORTED = "unsupported"
    STALE_PROPOSAL = "stale_proposal"
    INVALID_PROPOSAL = "invalid_proposal"
    BUDGET_EXHAUSTED = "budget_exhausted"
    RUN_TERMINATED = "run_terminated"
    TIMED_OUT = "timed_out"
    EXECUTION_ERROR = "execution_error"


# --- Task definition (reviewed catalog data) --------------------------------


class ApprovedScope(BaseModel):
    """Exact destinations and parameter limits the Scope Guard will allow."""

    model_config = STRICT_FROZEN

    fixture_id: Slug
    origin: Literal["https://task-fixtures.invalid"] = SYNTHETIC_ORIGIN
    approved_paths: Annotated[tuple[FixturePath, ...], Field(min_length=1, max_length=8)]
    start_path: FixturePath
    permitted_actions: Annotated[tuple[ActionType, ...], Field(min_length=1, max_length=10)]
    allowed_keys: Annotated[tuple[AllowedKey, ...], Field(max_length=4)] = ()
    allowed_text_values: Annotated[tuple[SafeSample, ...], Field(max_length=4)] = ()
    viewport_width_min: Annotated[StrictInt, Field(ge=320, le=2560)] | None = None
    viewport_width_max: Annotated[StrictInt, Field(ge=320, le=2560)] | None = None
    network_egress: Literal["denied"] = "denied"
    external_navigation: Literal["denied"] = "denied"
    side_effects: Literal["local_fixture_only"] = "local_fixture_only"

    @model_validator(mode="after")
    def _validate_combinations(self) -> ApprovedScope:
        self._validate_paths()
        self._validate_actions()
        return self

    def _validate_paths(self) -> None:
        prefix = f"/{self.fixture_id}/"
        if len(set(self.approved_paths)) != len(self.approved_paths):
            raise ValueError("approved_paths must be unique")
        if any(not path.startswith(prefix) for path in self.approved_paths):
            raise ValueError("approved_paths must stay inside the fixture")
        if self.start_path not in self.approved_paths:
            raise ValueError("start_path must be an approved path")

    def _validate_actions(self) -> None:
        actions = set(self.permitted_actions)
        if len(actions) != len(self.permitted_actions):
            raise ValueError("permitted_actions must be unique")
        if not actions <= IMPLEMENTED_ACTIONS:
            raise ValueError("permitted_actions includes unsupported actions")
        if (ActionType.KEY_PRESS in actions) != bool(self.allowed_keys):
            raise ValueError("key_press requires (and is required by) allowed_keys")
        if (ActionType.TEXT_ENTRY in actions) != bool(self.allowed_text_values):
            raise ValueError("text_entry requires (and is required by) allowed_text_values")
        has_viewport = ActionType.VIEWPORT_CONFIGURE in actions
        has_range = self.viewport_width_min is not None and self.viewport_width_max is not None
        if has_viewport != has_range:
            raise ValueError("viewport_configure requires a viewport width range")
        if has_range and self.viewport_width_min > self.viewport_width_max:
            raise ValueError("viewport_width_min cannot exceed viewport_width_max")


class TaskLimits(BaseModel):
    """Hard execution budgets. Denied attempts count toward total steps."""

    model_config = STRICT_FROZEN

    max_total_steps: Annotated[StrictInt, Field(ge=1, le=MAX_TOTAL_STEPS)] = 40
    max_interactions: Annotated[StrictInt, Field(ge=0, le=MAX_TOTAL_STEPS)] = 25
    max_observations: Annotated[StrictInt, Field(ge=0, le=MAX_TOTAL_STEPS)] = 30
    max_denied_attempts: Annotated[StrictInt, Field(ge=0, le=10)] = 4
    max_elapsed_seconds: Annotated[float, Field(gt=0, le=MAX_ELAPSED_SECONDS)] = 20.0
    per_operation_timeout_seconds: Annotated[
        float, Field(gt=0, le=MAX_OPERATION_TIMEOUT_SECONDS)
    ] = 3.0

    @model_validator(mode="after")
    def _validate_budget_consistency(self) -> TaskLimits:
        if self.max_interactions + self.max_observations < 1:
            raise ValueError("limits must allow at least one action")
        if self.per_operation_timeout_seconds > self.max_elapsed_seconds:
            raise ValueError("per-operation timeout cannot exceed the run budget")
        return self


class PageTransitionCondition(BaseModel):
    kind: Literal["page_transition"] = "page_transition"
    model_config = STRICT_FROZEN

    from_page_id: Slug
    to_page_id: Slug

    @model_validator(mode="after")
    def _distinct_pages(self) -> PageTransitionCondition:
        if self.from_page_id == self.to_page_id:
            raise ValueError("a transition needs different pages")
        return self


class ExpectedFieldValue(BaseModel):
    model_config = STRICT_FROZEN

    field_key: FormFieldKey
    value: SafeSample


class FormConfirmationCondition(BaseModel):
    kind: Literal["form_confirmation"] = "form_confirmation"
    model_config = STRICT_FROZEN

    status_from: Literal["idle"] = "idle"
    status_to: Literal["confirmed"] = "confirmed"
    expected_values: Annotated[tuple[ExpectedFieldValue, ...], Field(min_length=1, max_length=4)]


class ObservedFactCondition(BaseModel):
    kind: Literal["observed_fact"] = "observed_fact"
    model_config = STRICT_FROZEN

    fact_label: SafeSample
    expected_value: SafeSample


SuccessCondition = Annotated[
    Union[PageTransitionCondition, FormConfirmationCondition, ObservedFactCondition],
    Field(discriminator="kind"),
]


class NavigationStrategy(BaseModel):
    kind: Literal["navigation"] = "navigation"
    model_config = STRICT_FROZEN

    target_name: SafeSample
    expected_heading: SafeSample


class FormEntry(BaseModel):
    model_config = STRICT_FROZEN

    field_name: SafeSample
    field_key: FormFieldKey
    text: SafeSample


class FormStrategy(BaseModel):
    kind: Literal["synthetic_form"] = "synthetic_form"
    model_config = STRICT_FROZEN

    entries: Annotated[tuple[FormEntry, ...], Field(min_length=1, max_length=4)]
    submit_name: SafeSample
    confirmation_text: SafeSample


class RetrievalStrategy(BaseModel):
    kind: Literal["information_retrieval"] = "information_retrieval"
    model_config = STRICT_FROZEN

    fact_label: SafeSample


Strategy = Annotated[
    Union[NavigationStrategy, FormStrategy, RetrievalStrategy],
    Field(discriminator="kind"),
]


class FixtureExpectation(BaseModel):
    """Documentation of the fixture's *design*. The runner never reads this."""

    model_config = STRICT_FROZEN

    variant: FixtureVariant
    expected_status: TerminalStatus
    note: ShortText


class TaskDefinition(BaseModel):
    """Reviewed, server-side task. Clients may only reference ``task_id``."""

    model_config = STRICT_FROZEN

    schema_version: Literal["1.0"] = TASK_SCHEMA_VERSION
    task_id: Slug
    title: Annotated[StrictStr, Field(min_length=1, max_length=120)]
    objective: ShortText
    task_type: TaskType
    scope: ApprovedScope
    limits: TaskLimits = TaskLimits()
    success_conditions: Annotated[tuple[SuccessCondition, ...], Field(min_length=1, max_length=3)]
    barrier_rules: Annotated[tuple[BarrierKind, ...], Field(max_length=3)] = ()
    strategy: Strategy
    fixture_expectation: FixtureExpectation

    @model_validator(mode="after")
    def _validate_type_consistency(self) -> TaskDefinition:
        if self.strategy.kind != self.task_type.value:
            raise ValueError("strategy kind must match task_type")
        if any(c.kind != _CONDITION_FOR_TYPE[self.task_type] for c in self.success_conditions):
            raise ValueError("success condition does not match task_type")
        if len(set(self.barrier_rules)) != len(self.barrier_rules):
            raise ValueError("barrier_rules must be unique")
        if any(rule not in _BARRIERS_FOR_TYPE[self.task_type] for rule in self.barrier_rules):
            raise ValueError("barrier rule does not apply to this task_type")
        return self

    @property
    def start_url(self) -> str:
        return f"{self.scope.origin}{self.scope.start_path}"

    def to_public_summary(self) -> dict:
        """Catalog view for the UI. Excludes strategy values and expected facts."""
        return {
            "task_id": self.task_id,
            "title": self.title,
            "objective": self.objective,
            "task_type": self.task_type.value,
            "fixture_id": self.scope.fixture_id,
            "variant": self.fixture_expectation.variant.value,
            "fixture_design_expectation": {
                "status": self.fixture_expectation.expected_status.value,
                "note": self.fixture_expectation.note,
                "caution": (
                    "Describes this controlled fixture only. It is not read by the "
                    "runner and does not generalize to real sites or people."
                ),
            },
            "scope": {
                "mode": "offline_fixture",
                "fixture_id": self.scope.fixture_id,
                "approved_paths": list(self.scope.approved_paths),
                "permitted_actions": [a.value for a in self.scope.permitted_actions],
                "allowed_keys": [k.value for k in self.scope.allowed_keys],
                "network_egress": self.scope.network_egress,
                "external_navigation": self.scope.external_navigation,
                "side_effects": self.scope.side_effects,
            },
            "limits": self.limits.model_dump(mode="json"),
            "success_criterion": describe_success_conditions(self),
            "schema_version": self.schema_version,
        }


_CONDITION_FOR_TYPE = {
    TaskType.NAVIGATION: "page_transition",
    TaskType.SYNTHETIC_FORM: "form_confirmation",
    TaskType.INFORMATION_RETRIEVAL: "observed_fact",
}
_BARRIERS_FOR_TYPE = {
    TaskType.NAVIGATION: {BarrierKind.CONTROL_NOT_KEYBOARD_REACHABLE},
    TaskType.SYNTHETIC_FORM: {
        BarrierKind.CONTROL_NOT_KEYBOARD_REACHABLE,
        BarrierKind.CONTROL_NOT_KEYBOARD_OPERABLE,
    },
    TaskType.INFORMATION_RETRIEVAL: {BarrierKind.FACT_WITHOUT_TEXT_ALTERNATIVE},
}


def describe_success_conditions(task: TaskDefinition) -> list[str]:
    """Human-readable success criteria (no expected hidden values for retrieval)."""
    lines: list[str] = []
    for condition in task.success_conditions:
        if condition.kind == "page_transition":
            lines.append(
                f"Fixture page changes from '{condition.from_page_id}' to "
                f"'{condition.to_page_id}' through permitted actions."
            )
        elif condition.kind == "form_confirmation":
            lines.append(
                "Form status changes from idle to confirmed and recorded synthetic "
                "field values match the predefined samples (no network submission)."
            )
        else:
            lines.append(
                f"Observed value for '{condition.fact_label}' from a permitted "
                "observation equals the reviewed expected value."
            )
    return lines


# --- Persona + scope snapshots ---------------------------------------------


def persona_digest(profile: PersonaProfile) -> str:
    """Stable SHA-256 over the machine-relevant persona content."""
    document = profile.model_dump(mode="json", exclude={"created_at", "updated_at"})
    capabilities = document["capabilities"]
    # frozenset fields serialize in hash order; canonicalize before hashing.
    for set_field in ("allowed_actions", "allowed_keys"):
        capabilities[set_field] = sorted(capabilities[set_field])
    canonical = json.dumps(document, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class PersonaSnapshot(BaseModel):
    """Immutable persona configuration captured when a run starts."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0"] = "1.0"
    profile: PersonaProfile
    digest: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]

    @model_validator(mode="after")
    def _digest_matches_profile(self) -> PersonaSnapshot:
        if persona_digest(self.profile) != self.digest:
            raise ValueError("persona snapshot digest does not match its profile")
        if self.profile.review_status != ReviewStatus.ACTIVE:
            raise ValueError("only active personas can be snapshotted for a run")
        return self

    @classmethod
    def from_profile(cls, profile: PersonaProfile) -> PersonaSnapshot:
        frozen_copy = profile.model_copy(deep=True)
        return cls(profile=frozen_copy, digest=persona_digest(frozen_copy))

    def is_intact(self) -> bool:
        return persona_digest(self.profile) == self.digest


class EffectiveScope(BaseModel):
    """Per-run record of what could be attempted (persona AND scope)."""

    model_config = STRICT_FROZEN

    scope: ApprovedScope
    limits: TaskLimits
    effective_actions: tuple[ActionType, ...]
    effective_keys: tuple[AllowedKey, ...]
    effective_max_text_length: Annotated[StrictInt, Field(ge=0, le=200)]
    note: ShortText = (
        "Effective actions are the intersection of persona capabilities and "
        "approved scope. Both layers still decide every action independently."
    )


# --- Execution state ---------------------------------------------------------


class ActionProposal(BaseModel):
    """One typed, immutable request to the executor.

    ``rationale`` is untrusted explanatory text. It is never used for a
    decision and is only stored after sanitization.
    """

    model_config = STRICT_FROZEN

    run_id: RunId
    sequence: Annotated[StrictInt, Field(ge=1, le=MAX_TOTAL_STEPS + 10)]
    action: ActionType
    key: AllowedKey | None = None
    text: Annotated[StrictStr, Field(max_length=200)] = ""
    viewport_width: Annotated[StrictInt, Field(ge=320, le=2560)] | None = None
    zoom_percent: Annotated[StrictInt, Field(ge=100, le=400)] | None = None
    scroll_delta_y: Annotated[StrictInt, Field(ge=-2000, le=2000)] = 0
    rationale: Annotated[StrictStr, Field(max_length=200)] = ""

    def action_parameters(self) -> dict[str, object]:
        """Explicitly supplied action parameters (excludes identity/rationale)."""
        names = {"key", "text", "viewport_width", "zoom_percent", "scroll_delta_y"}
        return {
            name: getattr(self, name)
            for name in self.model_fields_set & names
            if getattr(self, name) is not None
        }


class DecisionSummary(BaseModel):
    model_config = STRICT_FROZEN

    layer: Literal["persona", "scope"]
    allowed: StrictBool
    reason_code: ReasonCode
    message: Annotated[StrictStr, Field(max_length=240)]


class TraceEvent(BaseModel):
    """Bounded, sanitized record of one proposal and its decisions."""

    model_config = STRICT_FROZEN

    sequence: Annotated[StrictInt, Field(ge=1, le=MAX_TRACE_EVENTS)]
    event_type: Literal["action", "observation"]
    action: str = Field(max_length=40)
    parameters: dict[str, Union[StrictStr, StrictInt]] = Field(default_factory=dict, max_length=6)
    persona_decision: DecisionSummary | None = None
    scope_decision: DecisionSummary | None = None
    outcome: ExecutionOutcome
    reason_code: ReasonCode
    started_offset_ms: Annotated[StrictInt, Field(ge=0)]
    duration_ms: Annotated[StrictInt, Field(ge=0)]
    network_denials: Annotated[StrictInt, Field(ge=0, le=1000)] = 0
    observation_summary: Annotated[StrictStr, Field(max_length=300)] | None = None
    note: Annotated[StrictStr, Field(max_length=200)] = ""


class EvidenceReference(BaseModel):
    model_config = STRICT_FROZEN

    evidence_id: Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{1,64}$")]
    kind: Literal["screenshot"] = "screenshot"
    sequence: Annotated[StrictInt, Field(ge=1, le=MAX_TRACE_EVENTS)]
    status: Literal["captured"] = "captured"
    content_type: Literal["image/png"] = "image/png"
    size_bytes: Annotated[StrictInt, Field(ge=0, le=2_500_000)]
    permitted_by: Annotated[tuple[Literal["persona", "scope"], ...], Field(min_length=2, max_length=2)]


class BudgetCounts(BaseModel):
    model_config = STRICT_FROZEN

    total_steps: Annotated[StrictInt, Field(ge=0)] = 0
    interactions: Annotated[StrictInt, Field(ge=0)] = 0
    observations: Annotated[StrictInt, Field(ge=0)] = 0
    denied_attempts: Annotated[StrictInt, Field(ge=0)] = 0
    network_denials: Annotated[StrictInt, Field(ge=0)] = 0
    elapsed_ms: Annotated[StrictInt, Field(ge=0)] = 0


# --- Observed / verified result ---------------------------------------------


class ConditionResult(BaseModel):
    model_config = STRICT_FROZEN

    kind: Literal["page_transition", "form_confirmation", "observed_fact"]
    satisfied: StrictBool
    detail: Annotated[StrictStr, Field(max_length=300)]


class BarrierFinding(BaseModel):
    """Positive evidence of a website barrier (never a policy restriction)."""

    model_config = STRICT_FROZEN

    kind: BarrierKind
    evidence_sequences: Annotated[tuple[StrictInt, ...], Field(max_length=40)]
    probe_confirmed: StrictBool
    detail: Annotated[StrictStr, Field(max_length=300)]


class RestrictionSummary(BaseModel):
    """Policy/scope restrictions, kept separate from observed barriers."""

    model_config = STRICT_FROZEN

    policy_denials: Annotated[StrictInt, Field(ge=0)] = 0
    scope_denials: Annotated[StrictInt, Field(ge=0)] = 0
    first_policy_reason: ReasonCode | None = None
    first_scope_reason: ReasonCode | None = None
    required_step_blocked_by: Literal["policy", "scope"] | None = None


class ObservedResult(BaseModel):
    """Sanitized state read by trusted verification (synthetic data only).

    ``observed_fact`` is what a permitted observation showed for the requested
    label, read by the verifier. ``claimed_value`` is the planner's answer: an
    untrusted claim kept for transparency, never evidence on its own.
    """

    model_config = STRICT_FROZEN

    page_id_before: Annotated[StrictStr, Field(max_length=64)] | None = None
    page_id_after: Annotated[StrictStr, Field(max_length=64)] | None = None
    form_status_before: Annotated[StrictStr, Field(max_length=32)] | None = None
    form_status_after: Annotated[StrictStr, Field(max_length=32)] | None = None
    recorded_values: dict[Annotated[str, Field(max_length=32)], Annotated[str, Field(max_length=80)]] = Field(
        default_factory=dict, max_length=4
    )
    recorded_values_label: Literal["synthetic sample values, not real data"] = (
        "synthetic sample values, not real data"
    )
    observed_fact: Annotated[StrictStr, Field(max_length=120)] | None = None
    claimed_value: Annotated[StrictStr, Field(max_length=120)] | None = None
    focus_stops_observed: Annotated[StrictInt, Field(ge=0, le=200)] = 0


class VerifiedOutcome(BaseModel):
    model_config = STRICT_FROZEN

    status: TerminalStatus
    reason_code: ReasonCode
    summary: ShortText
    expected_criteria: Annotated[tuple[StrictStr, ...], Field(max_length=3)]
    conditions: Annotated[tuple[ConditionResult, ...], Field(max_length=3)]
    barrier: BarrierFinding | None = None
    restrictions: RestrictionSummary = RestrictionSummary()
    observed: ObservedResult = ObservedResult()

    @model_validator(mode="after")
    def _barrier_only_for_barrier_status(self) -> VerifiedOutcome:
        is_barrier = self.status == TerminalStatus.ACCESSIBILITY_BARRIER
        if is_barrier and (self.barrier is None or not self.barrier.probe_confirmed):
            raise ValueError("accessibility_barrier requires confirmed positive evidence")
        if not is_barrier and self.barrier is not None:
            raise ValueError("barrier details are only valid for accessibility_barrier")
        if self.status == TerminalStatus.SUCCESS and not all(c.satisfied for c in self.conditions):
            raise ValueError("success requires every condition satisfied")
        if self.status == TerminalStatus.SUCCESS and not self.conditions:
            raise ValueError("success requires at least one verified condition")
        return self


_REJECTED_OUTCOMES = frozenset({
    ExecutionOutcome.DENIED_BY_PERSONA,
    ExecutionOutcome.DENIED_BY_SCOPE,
    ExecutionOutcome.UNSUPPORTED,
    ExecutionOutcome.STALE_PROPOSAL,
    ExecutionOutcome.INVALID_PROPOSAL,
    ExecutionOutcome.BUDGET_EXHAUSTED,
})


def _require_decisions_match_outcomes(trace: tuple[TraceEvent, ...]) -> None:
    for event in trace:
        persona, scope = event.persona_decision, event.scope_decision
        if event.outcome == ExecutionOutcome.EXECUTED:
            if persona is None or scope is None or not (persona.allowed and scope.allowed):
                raise ValueError("an executed event needs an allowing persona and scope decision")
        elif event.outcome == ExecutionOutcome.DENIED_BY_PERSONA:
            if persona is None or persona.allowed:
                raise ValueError("a persona denial needs a denying persona decision")
        elif event.outcome in {ExecutionOutcome.DENIED_BY_SCOPE, ExecutionOutcome.BUDGET_EXHAUSTED}:
            if scope is None or scope.allowed:
                raise ValueError("a scope denial needs a denying scope decision")


def _require_counts_match_trace(counts: BudgetCounts, trace: tuple[TraceEvent, ...]) -> None:
    executed = [event for event in trace if event.outcome == ExecutionOutcome.EXECUTED]
    expected = {
        "total_steps": len(trace),
        "interactions": sum(1 for event in executed if event.event_type == "action"),
        "observations": sum(1 for event in executed if event.event_type == "observation"),
        "denied_attempts": sum(1 for event in trace if event.outcome in _REJECTED_OUTCOMES),
        "network_denials": sum(event.network_denials for event in trace),
    }
    for name, value in expected.items():
        if getattr(counts, name) != value:
            raise ValueError(f"counts.{name} does not match the recorded trace")


def _require_decisions_match_trace(agent: AgentRunMetadata, trace: tuple[TraceEvent, ...]) -> None:
    """Each validated AI action is exactly one executor event; only an interruption may leave one in flight."""
    in_flight_allowed = agent.end_reason in _INTERRUPTED_END_REASONS
    if agent.action_decisions == len(trace):
        return
    if in_flight_allowed and agent.action_decisions == len(trace) + 1:
        return
    raise ValueError("AI action decisions do not match the recorded trace")


def _require_evidence_matches_screenshots(
    evidence: tuple[EvidenceReference, ...], trace: tuple[TraceEvent, ...]
) -> None:
    by_sequence = {event.sequence: event for event in trace}
    if len({item.evidence_id for item in evidence}) != len(evidence):
        raise ValueError("evidence ids must be unique")
    if len({item.sequence for item in evidence}) != len(evidence):
        raise ValueError("each trace event can back at most one evidence item")
    for item in evidence:
        event = by_sequence[item.sequence]
        if event.action != ActionType.OBSERVE_SCREENSHOT.value or event.outcome != ExecutionOutcome.EXECUTED:
            raise ValueError("evidence must come from an executed screenshot observation")


# --- AI planner metadata (Checkpoint 6) ----------------------------------------

NonNegativeInt = Annotated[StrictInt, Field(ge=0)]
AgentEndReason = Literal[
    "model_stop", "executor_terminal", "provider_failure", "invalid_output", "call_limit", "time_limit",
    "no_progress", "request_too_large", "input_error", "cancelled", "run_timeout", "run_error", "not_started",
]
AgentStopClaim = Literal[
    "task_completed", "answer_found", "answer_not_found", "target_not_found", "activation_no_effect",
    "required_step_blocked", "cannot_continue",
]
_INTERRUPTED_END_REASONS = frozenset({"cancelled", "run_timeout", "run_error"})
DETERMINISTIC_DISCLAIMERS = (
    "Deterministic run on a controlled offline fixture; not a real website or person.",
    "Accessibility-oriented approximation; not disability simulation, a real screen "
    "reader, or WCAG certification.",
    "No network access, credentials, purchases, or real submissions occurred.",
)
AI_DISCLAIMERS = (
    "AI-planned run on a controlled offline fixture; not a real website or person.",
    "Accessibility-oriented approximation; not disability simulation, a real screen "
    "reader, or WCAG certification.",
    "Only permitted synthetic text observations were sent to the configured model provider; "
    "no screenshots, credentials, purchases, or real submissions.",
    "The outcome was decided by trusted verification, not by the model's claims.",
)
TEST_DOUBLE_DISCLAIMER = (
    "Planner replies came from an injected test double, not a live model: this shows "
    "integration and guard behaviour only, not model capability."
)


class AgentUsage(BaseModel):
    model_config = STRICT_FROZEN

    reported_calls: NonNegativeInt = 0
    input_tokens: NonNegativeInt | None = None
    output_tokens: NonNegativeInt | None = None
    total_tokens: NonNegativeInt | None = None
    thoughts_tokens: NonNegativeInt | None = None
    note: Literal["Provider-reported token counts; null means not reported. Not a cost figure."] = (
        "Provider-reported token counts; null means not reported. Not a cost figure."
    )


class AgentBudgetSnapshot(BaseModel):
    model_config = STRICT_FROZEN

    max_calls: Annotated[StrictInt, Field(ge=1, le=100)]
    max_transient_retries: Annotated[StrictInt, Field(ge=0, le=10)]
    max_repairs: Annotated[StrictInt, Field(ge=0, le=10)]
    per_call_timeout_seconds: Annotated[float, Field(gt=0, le=60)]
    max_request_bytes: Annotated[StrictInt, Field(ge=1, le=262_144)]
    max_output_tokens: Annotated[StrictInt, Field(ge=1, le=8192)]
    no_progress_step_limit: Annotated[StrictInt, Field(ge=1, le=MAX_TOTAL_STEPS)]
    repeat_limit: Annotated[StrictInt, Field(ge=2, le=MAX_TOTAL_STEPS)]


class AgentRunMetadata(BaseModel):
    """Bounded, sanitized diagnostics for an AI-planned run. No prompts, replies or keys."""

    model_config = STRICT_FROZEN

    metadata_version: Literal["1.0"] = "1.0"
    protocol_version: Literal["1.0"] = "1.0"
    provider: Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_.-]{0,39}$")]
    model: Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_.-]{0,63}$")]
    provenance: Literal["live_provider", "injected_test_double"]
    end_reason: AgentEndReason
    end_reason_code: ReasonCode
    model_stop_claim: AgentStopClaim | None = None
    provider_calls: NonNegativeInt
    transient_retries: NonNegativeInt
    repair_attempts: NonNegativeInt
    invalid_replies: NonNegativeInt
    provider_errors: NonNegativeInt
    action_decisions: NonNegativeInt
    stop_decisions: Annotated[StrictInt, Field(ge=0, le=1)]
    interrupted_calls: Annotated[StrictInt, Field(ge=0, le=1)] = 0
    rejected_reply_codes: Annotated[tuple[ReasonCode, ...], Field(max_length=10)] = ()
    no_progress_detected: StrictBool = False
    provider_elapsed_ms: NonNegativeInt
    usage: AgentUsage
    budget: AgentBudgetSnapshot
    data_shared: Literal["task brief, persona capability summary, permitted text observations"] = (
        "task brief, persona capability summary, permitted text observations"
    )
    screenshots_shared: Literal[False] = False

    @model_validator(mode="after")
    def _counts_are_consistent(self) -> AgentRunMetadata:
        outcomes = (self.action_decisions + self.stop_decisions + self.invalid_replies + self.provider_errors
                    + self.interrupted_calls)
        if self.provider_calls != outcomes:
            raise ValueError("every provider call must end as exactly one decision, rejection, error or interruption")
        if self.interrupted_calls and self.end_reason not in _INTERRUPTED_END_REASONS:
            raise ValueError("only an interrupted run can leave a provider call unfinished")
        budget = self.budget
        if self.provider_calls > budget.max_calls or self.repair_attempts > budget.max_repairs:
            raise ValueError("planner counts exceed the recorded budget")
        if self.transient_retries > budget.max_transient_retries:
            raise ValueError("planner retries exceed the recorded budget")
        if len(self.rejected_reply_codes) > self.invalid_replies:
            raise ValueError("more rejection codes than rejected replies")
        stopped = self.end_reason == "model_stop"
        if stopped != (self.stop_decisions == 1) or stopped != (self.model_stop_claim is not None):
            raise ValueError("a model stop needs exactly one stop decision and its claim")
        if self.no_progress_detected != (self.end_reason == "no_progress"):
            raise ValueError("no_progress_detected must match the end reason")
        return self


class TaskRunRecord(BaseModel):
    """Durable, validated record of one task run (deterministic or AI-planned)."""

    model_config = STRICT_FROZEN

    schema_version: Literal["1.0", "1.1"] = TASK_RUN_SCHEMA_VERSION
    run_id: RunId
    app_version: Annotated[StrictStr, Field(max_length=16)]
    mode: Literal["offline_fixture"] = "offline_fixture"
    planner_mode: Literal["deterministic", "ai"] = "deterministic"
    agent: AgentRunMetadata | None = None
    created_at: Annotated[StrictStr, Field(max_length=40)]
    finished_at: Annotated[StrictStr, Field(max_length=40)]
    duration_ms: Annotated[StrictInt, Field(ge=0)]
    task: TaskDefinition
    persona: Annotated[PersonaSnapshot, Field(strict=False)]
    effective_scope: EffectiveScope
    outcome: VerifiedOutcome
    counts: BudgetCounts
    trace: Annotated[tuple[TraceEvent, ...], Field(max_length=MAX_TRACE_EVENTS)]
    evidence: Annotated[tuple[EvidenceReference, ...], Field(max_length=MAX_EVIDENCE_ITEMS)] = ()
    disclaimers: Annotated[tuple[StrictStr, ...], Field(max_length=6)] = DETERMINISTIC_DISCLAIMERS

    @model_validator(mode="after")
    def _planner_metadata_is_consistent(self) -> TaskRunRecord:
        if self.schema_version == LEGACY_TASK_RUN_SCHEMA_VERSION and (
            self.planner_mode != "deterministic" or self.agent is not None
        ):
            raise ValueError("schema 1.0 records can only describe deterministic runs")
        if (self.planner_mode == "ai") != (self.agent is not None):
            raise ValueError("AI planner metadata is required for, and only for, AI runs")
        if self.outcome.status == TerminalStatus.PLANNER_ERROR and self.planner_mode != "ai":
            raise ValueError("planner_error only describes AI-planned runs")
        if self.agent is not None:
            _require_decisions_match_trace(self.agent, self.trace)
        return self

    @model_validator(mode="after")
    def _evidence_matches_trace(self) -> TaskRunRecord:
        sequences = {event.sequence for event in self.trace}
        if any(item.sequence not in sequences for item in self.evidence):
            raise ValueError("evidence must reference a recorded trace event")
        return self

    @model_validator(mode="after")
    def _trace_is_internally_consistent(self) -> TaskRunRecord:
        """Reject a record whose trace, counts or evidence disagree with each other.

        Applied on write and again on read, so a truncated or edited row is
        treated as absent instead of being displayed as a trustworthy trace.
        """
        trace = self.trace
        if [event.sequence for event in trace] != list(range(1, len(trace) + 1)):
            raise ValueError("trace sequences must be contiguous from 1")
        _require_decisions_match_outcomes(trace)
        _require_counts_match_trace(self.counts, trace)
        _require_evidence_matches_screenshots(self.evidence, trace)
        barrier = self.outcome.barrier
        if barrier is not None and not set(barrier.evidence_sequences) <= {e.sequence for e in trace}:
            raise ValueError("barrier evidence must reference recorded trace events")
        return self

    def to_summary(self) -> dict:
        return {
            "run_id": self.run_id,
            "created_at": self.created_at,
            "task_id": self.task.task_id,
            "task_title": self.task.title,
            "task_type": self.task.task_type.value,
            "fixture_id": self.task.scope.fixture_id,
            "persona_id": self.persona.profile.id,
            "status": self.outcome.status.value,
            "duration_ms": self.duration_ms,
            "action_count": self.counts.total_steps,
            "planner_mode": self.planner_mode,
            "planner_provenance": self.agent.provenance if self.agent else None,
        }


class TaskRunRequest(BaseModel):
    """Client request: identifiers plus an explicit planner opt-in. No URLs, scopes, predicates,
    budgets, providers, models or instructions."""

    model_config = ConfigDict(extra="forbid", strict=True)

    task_id: Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$")]
    persona_id: Annotated[str, StringConstraints(pattern=r"^[a-z0-9_-]{1,64}$")]
    planner_mode: Literal["deterministic", "ai"] = "deterministic"
