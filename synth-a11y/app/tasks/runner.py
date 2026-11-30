"""Orchestrates one task run end to end (offline fixtures only).

Privileged steps live here and nowhere a planner can reach: resolving the task
and persona on the server, selecting the planner (deterministic by default; AI
only on explicit request and only with a configured provider), building
immutable snapshots, launching the contained browser, loading the start page,
capturing the *initial* state, running the planner through the single
executor, trusted verification, and persistence. Cleanup (pages, context,
browser) is always performed in ``finally`` blocks inside the sandbox context
manager. AI mode never falls back to the deterministic planner.
"""
from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable
from uuid import uuid4

from playwright.async_api import Error as PlaywrightError

from ..agent.config import SETUP_INSTRUCTIONS, load_agent_settings
from ..agent.gemini import GeminiPlanningProvider
from ..agent.provider import PlanningProvider
from ..agent.session import END_TIME_LIMIT, PlanningBudget, PlanningSession, SessionStats
from ..personas.library import get_persona
from ..personas.policy import validate_profile_invariants
from ..personas.schema import PersonaProfile
from ..scanner.report import APP_VERSION
from .actuator import PageGateway
from .ai_planner import AiPlanner, AiPlanOutcome, BudgetMeter, ProgressGuard, build_agent_inputs
from .catalog import get_task
from .executor import TaskExecutor
from .fixtures import FixtureSite, get_fixture_site
from .models import (
    AI_DISCLAIMERS,
    DETERMINISTIC_DISCLAIMERS,
    TEST_DOUBLE_DISCLAIMER,
    AgentBudgetSnapshot,
    AgentRunMetadata,
    AgentUsage,
    BudgetCounts,
    EffectiveScope,
    PersonaSnapshot,
    TaskDefinition,
    TaskRunRecord,
    TerminalStatus,
    VerifiedOutcome,
)
from .planners import PLANNERS, PlannerHandle, PlannerReport, StopReason
from .sandbox import Sandbox, open_sandbox
from .scope_guard import authorize_request, refuse_external_target
from .verifier import (
    PageState,
    TrustedProbe,
    fixture_starts_clean,
    interrupted_outcome,
    precondition_outcome,
    setup_failure_outcome,
    verify_run,
)

LAUNCH_ALLOWANCE_SECONDS = 15.0
REASON_RUN_TIMEOUT = "RUN_TIMEOUT"
REASON_RUN_CANCELLED = "RUN_CANCELLED"
REASON_START_UNAVAILABLE = "START_PAGE_UNAVAILABLE"
REASON_START_BLOCKED = "START_PAGE_BLOCKED"
REASON_FIXTURE_REQUESTED_BLOCKED = "FIXTURE_REQUESTED_BLOCKED_RESOURCE"
REASON_BROWSER_ERROR = "BROWSER_ERROR"
AI_PLANNING_BUDGET = PlanningBudget()
_LABEL_UNSAFE = re.compile(r"[^a-z0-9_.-]+")


class TaskRunRefused(Exception):
    """A request refused before any browser work (no run record is created)."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


@dataclass(frozen=True)
class PlannerSelection:
    """Which planner drives the run. Chosen by trusted code, never by a model."""

    mode: str = "deterministic"
    provider: PlanningProvider | None = None
    provenance: str | None = None


DETERMINISTIC = PlannerSelection()


@dataclass
class _RunState:
    task: TaskDefinition
    site: FixtureSite
    persona: PersonaSnapshot
    run_id: str
    planner: PlannerSelection = DETERMINISTIC
    executor: TaskExecutor | None = None
    initial: PageState = field(default_factory=PageState)
    outcome: VerifiedOutcome | None = None
    session: PlanningSession | None = None
    ai_planner: AiPlanner | None = None
    ai_outcome: AiPlanOutcome | None = None


def new_run_id() -> str:
    return uuid4().hex


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


# --- server-side resolution -------------------------------------------------------


def resolve_run_request(task_id: str, persona_id: str) -> tuple[TaskDefinition, FixtureSite, PersonaProfile]:
    """Resolve identifiers to reviewed server-side objects, refusing anything else."""
    task = get_task(task_id)
    if task is None:
        raise TaskRunRefused(404, "TASK_NOT_FOUND", "Unknown task id")
    site = get_fixture_site(task.scope.fixture_id)
    target = refuse_external_target(task.scope.fixture_id)
    if site is None or not target.allowed:
        raise TaskRunRefused(422, target.reason_code, target.message)
    profile = get_persona(persona_id)
    if profile is None:
        raise TaskRunRefused(404, "PERSONA_NOT_FOUND", "Unknown persona id")
    return task, site, _require_usable_persona(profile)


def _require_usable_persona(profile: PersonaProfile) -> PersonaProfile:
    if not profile.is_usable():
        raise TaskRunRefused(
            422, "PERSONA_NOT_ACTIVE",
            f"Persona '{profile.id}' is {profile.review_status.value}; only active personas can run tasks",
        )
    try:
        validate_profile_invariants(profile)
    except ValueError as exc:
        raise TaskRunRefused(422, "PERSONA_INVALID", str(exc)) from exc
    return profile


def select_planner(planner_mode: str, provider: PlanningProvider | None = None) -> PlannerSelection:
    """Resolve the requested planner before any browser work. AI never falls back silently.

    ``provider`` is an in-process injection point for tests and local harnesses;
    the HTTP API cannot reach it. Provenance is decided here from the object's
    class, not from anything the provider says about itself.
    """
    if planner_mode == "deterministic":
        if provider is not None:
            raise ValueError("a planning provider is only used in AI mode")
        return DETERMINISTIC
    if planner_mode != "ai":
        raise TaskRunRefused(422, "PLANNER_MODE_INVALID", "Unknown planner mode")
    if provider is not None:
        return PlannerSelection("ai", provider, provider_provenance(provider))
    settings = load_agent_settings()
    if not settings.ready:
        raise TaskRunRefused(
            503, f"AI_PLANNER_{settings.status.upper()}",
            f"The AI planner is unavailable ({settings.reason_code}). No run was started. {SETUP_INSTRUCTIONS}",
        )
    return PlannerSelection("ai", settings.create_provider(), "live_provider")


def provider_provenance(provider: PlanningProvider) -> str:
    if isinstance(provider, GeminiPlanningProvider) and provider.uses_default_transport:
        return "live_provider"
    return "injected_test_double"


def build_effective_scope(task: TaskDefinition, persona: PersonaSnapshot) -> EffectiveScope:
    caps = persona.profile.capabilities
    scope = task.scope
    longest_sample = max((len(v) for v in scope.allowed_text_values), default=0)
    return EffectiveScope(
        scope=scope,
        limits=task.limits,
        effective_actions=tuple(a for a in scope.permitted_actions if a in caps.allowed_actions),
        effective_keys=tuple(k for k in scope.allowed_keys if k in caps.allowed_keys),
        effective_max_text_length=min(caps.max_text_entry_length, longest_sample),
    )


# --- public entry points ------------------------------------------------------------


async def run_task(
    task_id: str,
    persona_id: str,
    persist: Callable[[TaskRunRecord], None] | None = None,
    *,
    planner_mode: str = "deterministic",
    provider: PlanningProvider | None = None,
) -> TaskRunRecord:
    """Resolve identifiers server-side, select the planner, execute, persist. The API entry point."""
    task, site, profile = resolve_run_request(task_id, persona_id)
    planner = select_planner(planner_mode, provider)
    return await execute_task(task, site, profile, persist=persist, planner=planner)


async def execute_task(
    task: TaskDefinition,
    site: FixtureSite,
    profile: PersonaProfile,
    *,
    persist: Callable[[TaskRunRecord], None] | None = None,
    run_id: str | None = None,
    planner: PlannerSelection = DETERMINISTIC,
) -> TaskRunRecord:
    """Execute a validated task. ``persist`` is called exactly once, even on cancel."""
    persona = PersonaSnapshot.from_profile(_require_usable_persona(profile))
    state = _RunState(task=task, site=site, persona=persona, run_id=run_id or new_run_id(), planner=planner)
    created_at, started = _utc_now(), time.monotonic()
    cancelled: asyncio.CancelledError | None = None
    try:
        await _drive_with_deadline(state)
    except asyncio.CancelledError as exc:
        cancelled = exc
        _record_interruption(state, TerminalStatus.CANCELLED, REASON_RUN_CANCELLED)
    record = _build_record(state, created_at, started)
    if persist is not None:
        persist(record)
    if cancelled is not None:
        raise cancelled
    return record


async def _drive_with_deadline(state: _RunState) -> None:
    deadline = state.task.limits.max_elapsed_seconds + LAUNCH_ALLOWANCE_SECONDS
    try:
        await asyncio.wait_for(_drive(state), timeout=deadline)
    except asyncio.TimeoutError:
        _record_interruption(state, TerminalStatus.TIMEOUT, REASON_RUN_TIMEOUT)
    except (PlaywrightError, OSError):
        _record_interruption(state, TerminalStatus.EXECUTION_ERROR, REASON_BROWSER_ERROR)


def _record_interruption(state: _RunState, status: TerminalStatus, reason: str) -> None:
    if state.executor is not None:
        state.executor.mark_terminal(status, reason)
    state.outcome = interrupted_outcome(state.task, state.executor, state.initial, status, reason)


# --- the contained run ----------------------------------------------------------------


async def _drive(state: _RunState) -> None:
    task = state.task
    async with open_sandbox(task.scope, state.site) as sandbox:
        failure = await _load_start_page(state, sandbox)
        if failure is not None:
            state.outcome = failure
            return
        probe = TrustedProbe(sandbox.page, state.site)
        state.initial = await probe.read_state()
        if not fixture_starts_clean(task, state.initial):
            state.outcome = precondition_outcome(task, state.initial)
            return
        report = await _run_planner(state, sandbox)
        state.outcome = await verify_run(
            task=task, executor=state.executor, probe=probe, initial=state.initial, report=report
        )


async def _load_start_page(state: _RunState, sandbox: Sandbox) -> VerifiedOutcome | None:
    """Privileged setup: authorize and load the exact start URL, fail closed."""
    task = state.task
    decision = authorize_request(
        task.scope, task.start_url, method="GET", resource_type="document", is_main_frame=True
    )
    if not decision.allowed:
        return setup_failure_outcome(task, TerminalStatus.SCOPE_DENIED, REASON_START_BLOCKED)
    timeout_ms = int(task.limits.per_operation_timeout_seconds * 1000)
    try:
        await sandbox.page.goto(task.start_url, wait_until="load", timeout=timeout_ms)
    except PlaywrightError:
        return setup_failure_outcome(task, TerminalStatus.EXECUTION_ERROR, REASON_START_UNAVAILABLE)
    if sandbox.denials.count:
        return setup_failure_outcome(task, TerminalStatus.SCOPE_DENIED, REASON_FIXTURE_REQUESTED_BLOCKED)
    return None


async def _run_planner(state: _RunState, sandbox: Sandbox) -> PlannerReport:
    task = state.task
    gateway = PageGateway(sandbox.page, task.limits.per_operation_timeout_seconds)
    state.executor = TaskExecutor(
        run_id=state.run_id, task=task, persona=state.persona,
        gateway=gateway, denials=sandbox.denials,
    )
    handle = PlannerHandle(state.executor, task, state.persona)
    if state.planner.mode == "ai":
        report = await _run_ai_planner(state, handle)
    else:
        report = await PLANNERS[task.task_type.value](handle)
    if state.executor.terminal is not None:
        return PlannerReport(StopReason.RUN_TERMINATED)
    return report


async def _run_ai_planner(state: _RunState, handle: PlannerHandle) -> PlannerReport:
    """Same handle, executor and verifier as a deterministic run; a planner failure is terminal."""
    meter = BudgetMeter(state.executor)
    state.session = PlanningSession(
        state.planner.provider, AI_PLANNING_BUDGET, time_remaining=meter.seconds_remaining
    )
    state.ai_planner = AiPlanner(handle, state.session, meter, build_agent_inputs(handle.task, state.persona))
    outcome = await state.ai_planner.run()
    state.ai_outcome = outcome
    if outcome.planner_failed:
        state.executor.mark_terminal(_terminal_for_planner_failure(outcome), outcome.end_reason_code)
    return outcome.report


def _terminal_for_planner_failure(outcome: AiPlanOutcome) -> TerminalStatus:
    """Running out of the run's own time is a timeout; every other planner failure is planner_error."""
    return TerminalStatus.TIMEOUT if outcome.end_reason == END_TIME_LIMIT else TerminalStatus.PLANNER_ERROR


# --- record assembly ---------------------------------------------------------------------


def _build_record(state: _RunState, created_at: str, started: float) -> TaskRunRecord:
    outcome = state.outcome or interrupted_outcome(
        state.task, state.executor, state.initial,
        TerminalStatus.EXECUTION_ERROR, "RUN_ENDED_WITHOUT_OUTCOME",
    )
    executor = state.executor
    is_ai = state.planner.mode == "ai"
    return TaskRunRecord(
        run_id=state.run_id,
        app_version=APP_VERSION,
        planner_mode="ai" if is_ai else "deterministic",
        agent=_agent_metadata(state, outcome) if is_ai else None,
        created_at=created_at,
        finished_at=_utc_now(),
        duration_ms=int((time.monotonic() - started) * 1000),
        task=state.task,
        persona=state.persona,
        effective_scope=build_effective_scope(state.task, state.persona),
        outcome=outcome,
        counts=executor.counts() if executor else BudgetCounts(),
        trace=executor.trace if executor else (),
        evidence=executor.evidence if executor else (),
        disclaimers=_disclaimers(state.planner),
    )


def _disclaimers(planner: PlannerSelection) -> tuple[str, ...]:
    if planner.mode != "ai":
        return DETERMINISTIC_DISCLAIMERS
    if planner.provenance == "injected_test_double":
        return AI_DISCLAIMERS + (TEST_DOUBLE_DISCLAIMER,)
    return AI_DISCLAIMERS


def _agent_metadata(state: _RunState, outcome: VerifiedOutcome) -> AgentRunMetadata:
    stats = state.session.stats if state.session is not None else SessionStats()
    guard = state.ai_planner.guard if state.ai_planner is not None else ProgressGuard()
    end_reason, end_code, claim = _agent_end(state, outcome)
    budget = AI_PLANNING_BUDGET
    return AgentRunMetadata(
        provider=_safe_label(getattr(state.planner.provider, "provider_id", ""), 40),
        model=_safe_label(getattr(state.planner.provider, "model_id", ""), 64),
        provenance=state.planner.provenance,
        end_reason=end_reason,
        end_reason_code=end_code,
        model_stop_claim=claim,
        provider_calls=stats.calls,
        transient_retries=stats.transient_retries,
        repair_attempts=stats.repairs,
        invalid_replies=stats.invalid_replies,
        provider_errors=stats.provider_errors,
        action_decisions=stats.action_decisions,
        stop_decisions=stats.stop_decisions,
        interrupted_calls=stats.interrupted_calls,
        rejected_reply_codes=tuple(stats.rejection_codes),
        no_progress_detected=end_reason == "no_progress",
        provider_elapsed_ms=stats.provider_elapsed_ms,
        usage=AgentUsage(
            reported_calls=stats.usage_reported_calls, input_tokens=stats.input_tokens,
            output_tokens=stats.output_tokens, total_tokens=stats.total_tokens,
            thoughts_tokens=stats.thoughts_tokens,
        ),
        budget=AgentBudgetSnapshot(
            max_calls=budget.max_calls, max_transient_retries=budget.max_transient_retries,
            max_repairs=budget.max_repairs, per_call_timeout_seconds=budget.per_call_timeout_seconds,
            max_request_bytes=budget.max_request_bytes, max_output_tokens=budget.max_output_tokens,
            no_progress_step_limit=guard.no_progress_limit, repeat_limit=guard.repeat_limit,
        ),
    )


def _agent_end(state: _RunState, outcome: VerifiedOutcome) -> tuple[str, str, str | None]:
    """How the AI planner ended: its own outcome, or how the run around it was interrupted."""
    if state.ai_outcome is not None:
        claim = state.ai_outcome.stop_claim
        return state.ai_outcome.end_reason, state.ai_outcome.end_reason_code, claim.value if claim else None
    if outcome.status == TerminalStatus.CANCELLED:
        return "cancelled", outcome.reason_code, None
    if outcome.status == TerminalStatus.TIMEOUT:
        return "run_timeout", outcome.reason_code, None
    if state.session is None:
        return "not_started", outcome.reason_code, None
    return "run_error", outcome.reason_code, None


def _safe_label(value: object, limit: int) -> str:
    """Provider/model labels are self-reported by the provider object, so they are normalized."""
    cleaned = _LABEL_UNSAFE.sub("-", str(value).lower()).strip("-._")[:limit]
    return cleaned or "unknown"
