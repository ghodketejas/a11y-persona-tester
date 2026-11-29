"""Orchestrates one deterministic task run end to end (offline fixtures only).

Privileged steps live here and nowhere a planner can reach: resolving the task
and persona on the server, building immutable snapshots, launching the
contained browser, loading the start page, capturing the *initial* state,
running the planner through the single executor, trusted verification, and
persistence. Cleanup (pages, context, browser) is always performed in
``finally`` blocks inside the sandbox context manager.
"""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable
from uuid import uuid4

from playwright.async_api import Error as PlaywrightError

from ..personas.library import get_persona
from ..personas.policy import validate_profile_invariants
from ..personas.schema import PersonaProfile
from ..scanner.report import APP_VERSION
from .actuator import PageGateway
from .catalog import get_task
from .executor import TaskExecutor
from .fixtures import FixtureSite, get_fixture_site
from .models import (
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


class TaskRunRefused(Exception):
    """A request refused before any browser work (no run record is created)."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


@dataclass
class _RunState:
    task: TaskDefinition
    site: FixtureSite
    persona: PersonaSnapshot
    run_id: str
    executor: TaskExecutor | None = None
    initial: PageState = field(default_factory=PageState)
    outcome: VerifiedOutcome | None = None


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
) -> TaskRunRecord:
    """Resolve identifiers server-side, execute, persist. The API entry point."""
    task, site, profile = resolve_run_request(task_id, persona_id)
    return await execute_task(task, site, profile, persist=persist)


async def execute_task(
    task: TaskDefinition,
    site: FixtureSite,
    profile: PersonaProfile,
    *,
    persist: Callable[[TaskRunRecord], None] | None = None,
    run_id: str | None = None,
) -> TaskRunRecord:
    """Execute a validated task. ``persist`` is called exactly once, even on cancel."""
    persona = PersonaSnapshot.from_profile(_require_usable_persona(profile))
    state = _RunState(task=task, site=site, persona=persona, run_id=run_id or new_run_id())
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
    planner = PLANNERS[task.task_type.value]
    report = await planner(handle)
    if state.executor.terminal is not None:
        return PlannerReport(StopReason.RUN_TERMINATED)
    return report


# --- record assembly ---------------------------------------------------------------------


def _build_record(state: _RunState, created_at: str, started: float) -> TaskRunRecord:
    outcome = state.outcome or interrupted_outcome(
        state.task, state.executor, state.initial,
        TerminalStatus.EXECUTION_ERROR, "RUN_ENDED_WITHOUT_OUTCOME",
    )
    executor = state.executor
    return TaskRunRecord(
        run_id=state.run_id,
        app_version=APP_VERSION,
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
    )
