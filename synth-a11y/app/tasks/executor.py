"""The single executor path for deterministic task runs (Checkpoint 5).

Every interaction and observation, from any planner (today deterministic
scripts, CP6 an AI proposer later), goes through ``TaskExecutor.execute``:

    typed proposal
      -> immutable re-validation + identity/stale check
      -> budget gate (Scope Guard)
      -> persona policy (``evaluate_action``)
      -> independent Scope Guard (class, parameters, pre-flight on the target)
      -> implemented-action check
      -> execute exactly the validated parameters via ``PageGateway``
      -> containment/location post-check
      -> bounded observation + sanitized trace event

A denial returns before any browser method is called and never leaks the
observation it would have produced. Browser setup and trusted success
verification are separate privileged internals (``sandbox`` / ``verifier``) and
are not actions available to a planner.
"""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Callable, Mapping

from playwright.async_api import Error as PlaywrightError, TimeoutError as PlaywrightTimeout
from pydantic import ValidationError

from ..personas.policy import evaluate_action
from ..personas.schema import (
    ActionType,
    AllowedKey,
    OBSERVATION_ACTIONS,
    ProposedAction,
)
from ..scanner.evidence import ensure_run_dir, safe_evidence_path
from .actuator import PageGateway, bounded_element_index
from .models import (
    IMPLEMENTED_ACTIONS,
    INTERACTION_KINDS,
    MAX_EVIDENCE_ITEMS,
    MAX_TRACE_EVENTS,
    ActionProposal,
    BudgetCounts,
    DecisionSummary,
    EvidenceReference,
    ExecutionOutcome,
    PersonaSnapshot,
    TaskDefinition,
    TerminalStatus,
    TraceEvent,
)
from .sanitize import sanitize_text
from .sandbox import DenialLog
from .scope_guard import (
    ActivationFacts,
    BudgetState,
    GuardDecision,
    SCOPE_LOCATION_DENIED,
    authorize_action,
    authorize_activation,
    authorize_budget,
    authorize_location,
    authorize_text_target,
    terminal_status_for_budget_reason,
)

REASON_ALLOWED = "ALLOWED"
REASON_INVALID_PROPOSAL = "INVALID_PROPOSAL"
REASON_STALE_PROPOSAL = "STALE_PROPOSAL"
REASON_RUN_TERMINATED = "RUN_TERMINATED"
REASON_UNSUPPORTED_ACTION = "UNSUPPORTED_ACTION"
REASON_OPERATION_TIMEOUT = "OPERATION_TIMEOUT"
REASON_BROWSER_ERROR = "BROWSER_ERROR"
REASON_EVIDENCE_ERROR = "EVIDENCE_ERROR"
REASON_SNAPSHOT_TAMPERED = "DENIED_SNAPSHOT_TAMPERED"
REASON_EVIDENCE_LIMIT = "SCOPE_EVIDENCE_LIMIT"
MAX_SCREENSHOT_BYTES = 2_500_000
MAX_SUMMARY_CHARS = 300
_ACTIVATION_KEYS = frozenset({AllowedKey.ENTER, AllowedKey.SPACE})


@dataclass(frozen=True)
class ObservationPayload:
    """In-memory observation for the planner. Only a short summary is stored."""

    kind: ActionType
    text: str = ""
    data: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class ExecutionResult:
    sequence: int
    outcome: ExecutionOutcome
    reason_code: str
    persona_decision: DecisionSummary | None = None
    scope_decision: DecisionSummary | None = None
    observation: ObservationPayload | None = None
    evidence: EvidenceReference | None = None
    terminal: TerminalStatus | None = None

    @property
    def executed(self) -> bool:
        return self.outcome == ExecutionOutcome.EXECUTED

    @property
    def blocked_by(self) -> str | None:
        if self.outcome == ExecutionOutcome.DENIED_BY_PERSONA:
            return "policy"
        if self.outcome in {ExecutionOutcome.DENIED_BY_SCOPE, ExecutionOutcome.BUDGET_EXHAUSTED}:
            return "scope"
        return None


@dataclass(frozen=True)
class _Verdict:
    """A rejection decided before any browser call."""

    outcome: ExecutionOutcome
    reason_code: str
    persona: DecisionSummary | None = None
    scope: DecisionSummary | None = None
    terminal: TerminalStatus | None = None


@dataclass(frozen=True)
class _Approval:
    """Both layers allowed this exact validated proposal."""

    persona: DecisionSummary
    scope: DecisionSummary


class _ScopeBlocked(Exception):
    """Raised by trusted pre-flight checks before an effectful call."""

    def __init__(self, decision: GuardDecision, element_index: int | None = None) -> None:
        super().__init__(decision.reason_code)
        self.decision = decision
        self.element_index = element_index


@dataclass(frozen=True)
class PreflightDenial:
    """Which element held focus when the Scope Guard pre-flight refused an Enter/Space or text entry.

    Trusted, kept for verification only (to tie a claimed "required step blocked"
    to the required control), never shown to a planner.
    """

    sequence: int
    action: ActionType
    element_index: int | None


@dataclass(frozen=True)
class ActivationRecord:
    """Which element held focus when an activation key was actually pressed.

    Read by trusted code immediately before the press (the same read the Scope
    Guard pre-flight uses), kept for verification only, never shown to a planner.
    """

    sequence: int
    key: AllowedKey
    on_body: bool
    element_index: int | None


@dataclass
class _Performed:
    observation: ObservationPayload | None = None
    evidence: EvidenceReference | None = None
    summary: str | None = None
    focus_index: int | None = None
    activation: tuple[AllowedKey, ActivationFacts] | None = None


@dataclass(frozen=True)
class ObservedText:
    """Bounded in-memory observation kept for trusted verification only."""

    sequence: int
    kind: ActionType
    text: str


class TaskExecutor:
    def __init__(
        self,
        *,
        run_id: str,
        task: TaskDefinition,
        persona: PersonaSnapshot,
        gateway: PageGateway,
        denials: DenialLog,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._run_id = run_id
        self._task = task
        self._scope = task.scope
        self._limits = task.limits
        self._persona = persona
        self._gateway = gateway
        self._denials = denials
        self._clock = clock
        self._started = clock()
        self._denials_seen = denials.count
        self._trace: list[TraceEvent] = []
        self._observed: list[ObservedText] = []
        self._focus_states: list[tuple[int, dict]] = []
        self._activations: list[ActivationRecord] = []
        self._preflight_denials: list[PreflightDenial] = []
        self._evidence: list[EvidenceReference] = []
        self._counts = {"interactions": 0, "observations": 0, "denied": 0, "network": 0}
        self._terminal: TerminalStatus | None = None
        self._terminal_reason: str | None = None

    # --- read-only views for the runner / verifier ----------------------------

    @property
    def run_id(self) -> str:
        return self._run_id

    @property
    def next_sequence(self) -> int:
        return len(self._trace) + 1

    @property
    def terminal(self) -> TerminalStatus | None:
        return self._terminal

    @property
    def terminal_reason(self) -> str | None:
        return self._terminal_reason

    @property
    def trace(self) -> tuple[TraceEvent, ...]:
        return tuple(self._trace)

    @property
    def evidence(self) -> tuple[EvidenceReference, ...]:
        return tuple(self._evidence)

    @property
    def observed_texts(self) -> tuple[ObservedText, ...]:
        return tuple(self._observed)

    @property
    def focus_states(self) -> tuple[tuple[int, dict], ...]:
        """(sequence, focus data) per executed focus reading, incl. trusted ``element_index``."""
        return tuple((sequence, dict(data)) for sequence, data in self._focus_states)

    @property
    def activations(self) -> tuple[ActivationRecord, ...]:
        return tuple(self._activations)

    @property
    def preflight_denials(self) -> tuple[PreflightDenial, ...]:
        return tuple(self._preflight_denials)

    @property
    def persona_snapshot(self) -> PersonaSnapshot:
        return self._persona

    @property
    def limits(self):
        return self._limits

    def elapsed_seconds(self) -> float:
        return max(0.0, self._clock() - self._started)

    def counts(self) -> BudgetCounts:
        return BudgetCounts(
            total_steps=len(self._trace),
            interactions=self._counts["interactions"],
            observations=self._counts["observations"],
            denied_attempts=self._counts["denied"],
            network_denials=self._counts["network"],
            elapsed_ms=int(self.elapsed_seconds() * 1000),
        )

    def mark_terminal(self, status: TerminalStatus, reason: str) -> None:
        """Runner-level terminal (cancel, overall timeout). First terminal wins."""
        if self._terminal is None:
            self._terminal, self._terminal_reason = status, reason

    # --- the single execution path -----------------------------------------------

    async def execute(self, proposal: object) -> ExecutionResult:
        began = self._clock()
        if self._terminal is not None:
            return self._terminated_result()
        snapshot = self._revalidated(proposal)
        verdict = self._authorize(snapshot)
        if isinstance(verdict, _Verdict):
            return self._finish_rejection(snapshot, verdict, began)
        return await self._perform_and_record(snapshot, verdict, began)

    def _revalidated(self, proposal: object) -> ActionProposal | None:
        """Copy through validation so a mutated/forged object cannot slip through."""
        if not isinstance(proposal, ActionProposal):
            return None
        try:
            return ActionProposal.model_validate(proposal.model_dump(exclude_unset=True), strict=True)
        except ValidationError:
            return None

    def _authorize(self, snapshot: ActionProposal | None) -> _Verdict | _Approval:
        if snapshot is None:
            return _Verdict(ExecutionOutcome.INVALID_PROPOSAL, REASON_INVALID_PROPOSAL)
        if snapshot.run_id != self._run_id or snapshot.sequence != self.next_sequence:
            return _Verdict(ExecutionOutcome.STALE_PROPOSAL, REASON_STALE_PROPOSAL)
        budget_verdict = self._budget_verdict(snapshot)
        if budget_verdict is not None:
            return budget_verdict
        persona_decision = self._persona_decision(snapshot)
        if not persona_decision.allowed:
            return _Verdict(
                ExecutionOutcome.DENIED_BY_PERSONA, persona_decision.reason_code, persona=persona_decision
            )
        scope_decision = authorize_action(self._scope, snapshot)
        if not scope_decision.allowed:
            return _Verdict(
                ExecutionOutcome.DENIED_BY_SCOPE,
                scope_decision.reason_code,
                persona=persona_decision,
                scope=scope_decision.to_summary(),
            )
        extra = self._evidence_limit_verdict(snapshot, persona_decision)
        if extra is not None:
            return extra
        if snapshot.action not in IMPLEMENTED_ACTIONS:
            return _Verdict(
                ExecutionOutcome.UNSUPPORTED,
                REASON_UNSUPPORTED_ACTION,
                persona=persona_decision,
                scope=scope_decision.to_summary(),
            )
        return _Approval(persona=persona_decision, scope=scope_decision.to_summary())

    def _budget_verdict(self, snapshot: ActionProposal) -> _Verdict | None:
        decision = authorize_budget(self._limits, self._budget_state(), snapshot.action)
        if decision.allowed:
            return None
        return _Verdict(
            ExecutionOutcome.BUDGET_EXHAUSTED,
            decision.reason_code,
            scope=decision.to_summary(),
            terminal=terminal_status_for_budget_reason(decision.reason_code),
        )

    def _evidence_limit_verdict(self, snapshot, persona_decision) -> _Verdict | None:
        if snapshot.action != ActionType.OBSERVE_SCREENSHOT:
            return None
        if len(self._evidence) < MAX_EVIDENCE_ITEMS:
            return None
        denial = DecisionSummary(
            layer="scope", allowed=False, reason_code=REASON_EVIDENCE_LIMIT,
            message="Evidence retention limit reached for this run",
        )
        return _Verdict(
            ExecutionOutcome.DENIED_BY_SCOPE, REASON_EVIDENCE_LIMIT, persona=persona_decision, scope=denial
        )

    def _budget_state(self) -> BudgetState:
        return BudgetState(
            total_steps=len(self._trace),
            interactions=self._counts["interactions"],
            observations=self._counts["observations"],
            denied_attempts=self._counts["denied"],
            elapsed_seconds=self.elapsed_seconds(),
        )

    def _persona_decision(self, snapshot: ActionProposal) -> DecisionSummary:
        if not self._persona.is_intact():
            return DecisionSummary(
                layer="persona", allowed=False, reason_code=REASON_SNAPSHOT_TAMPERED,
                message="Persona snapshot no longer matches its recorded digest",
            )
        policy_proposal = ProposedAction(action=snapshot.action, **snapshot.action_parameters())
        decision = evaluate_action(self._persona.profile, policy_proposal)
        return DecisionSummary(
            layer="persona",
            allowed=decision.allowed,
            reason_code=decision.reason_code,
            message=sanitize_text(decision.message, 240),
        )

    # --- rejection / execution recording -------------------------------------------

    def _finish_rejection(
        self, snapshot: ActionProposal | None, verdict: _Verdict, began: float
    ) -> ExecutionResult:
        self._counts["denied"] += 1
        if verdict.terminal is not None:
            self.mark_terminal(verdict.terminal, verdict.reason_code)
        event = self._append_event(snapshot, began, verdict.outcome, verdict.reason_code,
                                   persona=verdict.persona, scope=verdict.scope)
        return ExecutionResult(
            sequence=event.sequence,
            outcome=verdict.outcome,
            reason_code=verdict.reason_code,
            persona_decision=verdict.persona,
            scope_decision=verdict.scope,
            terminal=self._terminal,
        )

    async def _perform_and_record(
        self, snapshot: ActionProposal, approval: _Approval, began: float
    ) -> ExecutionResult:
        persona, scope = approval.persona, approval.scope
        try:
            performed = await self._perform(snapshot)
        except _ScopeBlocked as blocked:
            verdict = _Verdict(
                ExecutionOutcome.DENIED_BY_SCOPE, blocked.decision.reason_code,
                persona=persona, scope=blocked.decision.to_summary(),
            )
            result = self._finish_rejection(snapshot, verdict, began)
            self._preflight_denials.append(
                PreflightDenial(result.sequence, snapshot.action, blocked.element_index)
            )
            return result
        except (asyncio.TimeoutError, PlaywrightTimeout):
            return self._finish_failure(snapshot, began, persona, scope, TerminalStatus.TIMEOUT,
                                        ExecutionOutcome.TIMED_OUT, REASON_OPERATION_TIMEOUT)
        except (PlaywrightError, OSError, ValueError):
            return self._finish_failure(snapshot, began, persona, scope, TerminalStatus.EXECUTION_ERROR,
                                        ExecutionOutcome.EXECUTION_ERROR, REASON_BROWSER_ERROR)
        return self._finish_success(snapshot, began, persona, scope, performed)

    def _finish_failure(self, snapshot, began, persona, scope, terminal, outcome, reason) -> ExecutionResult:
        self.mark_terminal(terminal, reason)
        event = self._append_event(snapshot, began, outcome, reason, persona=persona, scope=scope)
        return ExecutionResult(
            sequence=event.sequence, outcome=outcome, reason_code=reason,
            persona_decision=persona, scope_decision=scope, terminal=self._terminal,
        )

    def _finish_success(self, snapshot, began, persona, scope, performed: _Performed) -> ExecutionResult:
        key = "observations" if snapshot.action in OBSERVATION_ACTIONS else "interactions"
        self._counts[key] += 1
        violation, blocked_requests = self._containment_violation()
        reason = violation or REASON_ALLOWED
        if violation:
            self.mark_terminal(TerminalStatus.SCOPE_DENIED, violation)
        event = self._append_event(
            snapshot, began, ExecutionOutcome.EXECUTED, reason, persona=persona, scope=scope,
            observation_summary=performed.summary, network_denials=blocked_requests,
            note="Containment blocked a request caused by this action" if violation else "",
        )
        self._remember_observation(event.sequence, performed)
        if performed.evidence is not None:
            self._evidence.append(performed.evidence)
        return ExecutionResult(
            sequence=event.sequence, outcome=ExecutionOutcome.EXECUTED, reason_code=reason,
            persona_decision=persona, scope_decision=scope, observation=performed.observation,
            evidence=performed.evidence, terminal=self._terminal,
        )

    def _terminated_result(self) -> ExecutionResult:
        return ExecutionResult(
            sequence=self.next_sequence, outcome=ExecutionOutcome.RUN_TERMINATED,
            reason_code=REASON_RUN_TERMINATED, terminal=self._terminal,
        )

    def _containment_violation(self) -> tuple[str | None, int]:
        """(reason, blocked request count) when the last action left the scope."""
        new_reasons = self._denials.reasons_since(self._denials_seen)
        self._denials_seen = self._denials.count
        self._counts["network"] += len(new_reasons)
        if new_reasons:
            return new_reasons[0], len(new_reasons)
        location = authorize_location(self._scope, self._gateway.current_url())
        return (None if location.allowed else SCOPE_LOCATION_DENIED), 0

    def _remember_observation(self, sequence: int, performed: _Performed) -> None:
        if performed.activation is not None:
            key, facts = performed.activation
            self._activations.append(ActivationRecord(
                sequence=sequence, key=key, on_body=facts.tag == "body",
                element_index=facts.element_index,
            ))
        observation = performed.observation
        if observation is None:
            return
        self._observed.append(ObservedText(sequence, observation.kind, observation.text))
        if observation.kind == ActionType.OBSERVE_FOCUS_STATE:
            data = {**observation.data, "element_index": performed.focus_index}
            self._focus_states.append((sequence, data))

    def _append_event(
        self, snapshot: ActionProposal | None, began: float, outcome: ExecutionOutcome,
        reason: str, *, persona=None, scope=None, observation_summary=None, note: str = "",
        network_denials: int = 0,
    ) -> TraceEvent:
        if len(self._trace) >= MAX_TRACE_EVENTS:
            raise RuntimeError("trace capacity exceeded")
        event = TraceEvent(
            sequence=len(self._trace) + 1,
            event_type=self._event_type(snapshot),
            action=snapshot.action.value if snapshot else "invalid",
            parameters=self._trace_parameters(snapshot),
            persona_decision=persona,
            scope_decision=scope,
            outcome=outcome,
            reason_code=reason,
            started_offset_ms=int(max(0.0, began - self._started) * 1000),
            duration_ms=int(max(0.0, self._clock() - began) * 1000),
            network_denials=min(1000, network_denials),
            observation_summary=observation_summary,
            note=sanitize_text(snapshot.rationale, 200) if snapshot and not note else note,
        )
        self._trace.append(event)
        return event

    @staticmethod
    def _event_type(snapshot: ActionProposal | None) -> str:
        if snapshot is not None and snapshot.action in OBSERVATION_ACTIONS:
            return "observation"
        return "action"

    def _trace_parameters(self, snapshot: ActionProposal | None) -> dict:
        if snapshot is None:
            return {}
        params: dict[str, str | int] = {}
        for name, value in snapshot.action_parameters().items():
            if name == "key":
                params["key"] = value.value
            elif name == "text":
                params["text_length"] = len(value)
                if value in self._scope.allowed_text_values:
                    params["synthetic_text"] = value
            else:
                params[name] = value
        return params

    # --- performing a validated action -----------------------------------------------

    async def _perform(self, snapshot: ActionProposal) -> _Performed:
        handlers = {
            ActionType.KEY_PRESS: self._do_key_press,
            ActionType.TEXT_ENTRY: self._do_text_entry,
            ActionType.VIEWPORT_CONFIGURE: self._do_viewport,
            ActionType.OBSERVE_ARIA_SNAPSHOT: self._observe_aria_snapshot,
            ActionType.OBSERVE_FOCUS_STATE: self._observe_focus_state,
            ActionType.OBSERVE_SCREENSHOT: self._observe_screenshot,
        }
        return await handlers[snapshot.action](snapshot)

    async def _do_key_press(self, snapshot: ActionProposal) -> _Performed:
        key = snapshot.key
        facts = None
        if key in _ACTIVATION_KEYS:
            facts = await self._gateway.read_activation_facts()
            decision = authorize_activation(self._scope, key, facts)
            if not decision.allowed:
                raise _ScopeBlocked(decision, facts.element_index)
        await self._gateway.press_key(key)
        if key in _ACTIVATION_KEYS:
            await self._gateway.settle_after_interaction()
        activation = (key, facts) if facts is not None else None
        return _Performed(summary=f"Pressed {key.value}", activation=activation)

    async def _do_text_entry(self, snapshot: ActionProposal) -> _Performed:
        facts = await self._gateway.read_activation_facts()
        decision = authorize_text_target(facts)
        if not decision.allowed:
            raise _ScopeBlocked(decision, facts.element_index)
        await self._gateway.type_text(snapshot.text)
        return _Performed(summary=f"Typed {len(snapshot.text)} synthetic characters")

    async def _do_viewport(self, snapshot: ActionProposal) -> _Performed:
        await self._gateway.set_viewport_width(snapshot.viewport_width)
        return _Performed(summary=f"Viewport width set to {snapshot.viewport_width}px (approximation)")

    async def _observe_aria_snapshot(self, snapshot: ActionProposal) -> _Performed:
        text = await self._gateway.read_aria_snapshot()
        payload = ObservationPayload(ActionType.OBSERVE_ARIA_SNAPSHOT, text=text)
        summary = sanitize_text(f"aria snapshot ({len(text)} chars): {text}", MAX_SUMMARY_CHARS)
        return _Performed(observation=payload, summary=summary)

    async def _observe_focus_state(self, snapshot: ActionProposal) -> _Performed:
        raw = await self._gateway.read_focus_state()
        data = _bounded_focus_data(raw)
        payload = ObservationPayload(ActionType.OBSERVE_FOCUS_STATE, text=_focus_text(data), data=data)
        index = None if data["is_body"] else bounded_element_index(raw.get("element_index"))
        return _Performed(observation=payload, summary=sanitize_text(payload.text, MAX_SUMMARY_CHARS),
                          focus_index=index)

    async def _observe_screenshot(self, snapshot: ActionProposal) -> _Performed:
        evidence_id = f"shot-{snapshot.sequence}"
        try:
            ensure_run_dir(self._run_id)
            path = safe_evidence_path(self._run_id, evidence_id)
        except ValueError as exc:
            raise ValueError("evidence path rejected") from exc
        size = await self._gateway.capture_screenshot(path)
        if size > MAX_SCREENSHOT_BYTES:
            path.unlink(missing_ok=True)
            raise ValueError("screenshot exceeded size limit")
        reference = EvidenceReference(
            evidence_id=evidence_id, sequence=snapshot.sequence, size_bytes=size,
            permitted_by=("persona", "scope"),
        )
        summary = f"Captured bounded screenshot {evidence_id} ({size} bytes); image not placed in the trace"
        return _Performed(evidence=reference, summary=summary)


def _bounded_focus_data(raw: dict) -> dict:
    if raw.get("is_body"):
        return {"is_body": True}
    return {
        "is_body": False,
        "tag": sanitize_text(raw.get("tag"), 20),
        "role": sanitize_text(raw.get("role"), 30),
        "input_type": sanitize_text(raw.get("input_type"), 20),
        "name": sanitize_text(raw.get("name"), 120),
        "disabled": bool(raw.get("disabled")),
    }


def _focus_text(data: dict) -> str:
    if data.get("is_body"):
        return "focus: document body (no control focused)"
    role = data.get("role") or data.get("tag")
    return f"focus: {role} '{data.get('name', '')}'"
