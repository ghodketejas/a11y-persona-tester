"""Deterministic task planners (scripted strategies, not AI).

A planner knows its objective and a fixed action *strategy*, but it never holds
a page, context or Playwright object. It can only submit typed proposals
through ``PlannerHandle`` to the single ``TaskExecutor`` path, and it receives
only the bounded observations the executor returns. It cannot force focus,
inject success state or bypass persona/scope decisions, and it does not decide
whether the task succeeded: that is verified independently.

CP6 note: an AI proposer would implement the same ``PlannerHandle`` contract
(propose typed actions, read bounded observations). It gets no extra authority.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

from pydantic import ValidationError

from ..personas.schema import ActionType, AllowedKey
from .executor import ExecutionResult, TaskExecutor
from .models import (
    ActionProposal,
    FormStrategy,
    NavigationStrategy,
    PersonaSnapshot,
    RetrievalStrategy,
    TaskDefinition,
)  # noqa: F401 - strategy types document the expected attribute shapes

MAX_TABS_PER_TARGET = 15
_ACTIVATION_KEYS = (AllowedKey.ENTER, AllowedKey.SPACE)
_TERM_LINE = re.compile(r"^\s*-\s*term:\s*(.+?)\s*$")
_DEFINITION_LINE = re.compile(r"^\s*-\s*definition:\s*(.+?)\s*$")


class StopReason(str, Enum):
    COMPLETED = "completed"
    TARGET_NOT_FOUND = "target_not_found"
    FACT_NOT_FOUND = "fact_not_found"
    ACTIVATION_NO_EFFECT = "activation_no_effect"
    REQUIRED_STEP_BLOCKED = "required_step_blocked"
    RUN_TERMINATED = "run_terminated"
    PLANNER_LIMIT = "planner_limit"


@dataclass(frozen=True)
class PlannerReport:
    stop_reason: StopReason
    blocked_by: str | None = None
    claimed_answer: str | None = None


@dataclass(frozen=True)
class PlannerTaskView:
    """What a planner may know about its task: objective, scope and strategy.

    Success conditions, barrier rules and fixture expectations are deliberately
    absent so a planner cannot echo an expected constant as its "observation".
    """

    task_id: str
    task_type: str
    objective: str
    scope: object
    strategy: object


class PlannerHandle:
    """Typed-proposal gateway. Deliberately exposes no browser objects."""

    def __init__(self, executor: TaskExecutor, task: TaskDefinition, persona: PersonaSnapshot) -> None:
        self._executor = executor
        self.task = PlannerTaskView(
            task_id=task.task_id,
            task_type=task.task_type.value,
            objective=task.objective,
            scope=task.scope,
            strategy=task.strategy,
        )
        self.persona = persona

    async def act(self, action: ActionType, *, rationale: str = "", **params) -> ExecutionResult:
        try:
            proposal = ActionProposal(
                run_id=self._executor.run_id,
                sequence=self._executor.next_sequence,
                action=action,
                rationale=rationale,
                **params,
            )
        except ValidationError:
            return await self._executor.execute(None)
        return await self._executor.execute(proposal)

    def persona_allows(self, action: ActionType) -> bool:
        """Declared capability only. The executor still decides every action."""
        return action in self.persona.profile.capabilities.allowed_actions


class _TabOutcome(str, Enum):
    FOUND = "found"
    TRAVERSAL_COMPLETE = "traversal_complete"
    LIMIT = "limit"
    BLOCKED = "blocked"


@dataclass
class _Traversal:
    seen: set
    last_blocked: ExecutionResult | None = None


def _names_match(observed: object, wanted: str) -> bool:
    return isinstance(observed, str) and observed.strip().casefold() == wanted.casefold()


def _report_for_blocked(result: ExecutionResult) -> PlannerReport:
    if result.terminal is not None:
        return PlannerReport(StopReason.RUN_TERMINATED)
    return PlannerReport(StopReason.REQUIRED_STEP_BLOCKED, blocked_by=result.blocked_by)


async def _low_vision_preamble(handle: PlannerHandle) -> None:
    """Optional, labeled approximation: narrow viewport for low-vision personas."""
    task = handle.task
    wanted = ActionType.VIEWPORT_CONFIGURE
    if wanted not in task.scope.permitted_actions:
        return
    if handle.persona.profile.base_profile_id.value != "low_vision":
        return
    await handle.act(wanted, viewport_width=task.scope.viewport_width_min,
                     rationale="Approximate a narrow viewport (not real zoom or vision)")


async def _tab_to(handle: PlannerHandle, name: str, traversal: _Traversal) -> _TabOutcome:
    """Press Tab and read focus until a control with ``name`` is focused."""
    for _ in range(MAX_TABS_PER_TARGET):
        pressed = await handle.act(ActionType.KEY_PRESS, key=AllowedKey.TAB)
        if not pressed.executed:
            traversal.last_blocked = pressed
            return _TabOutcome.BLOCKED
        focus = await handle.act(ActionType.OBSERVE_FOCUS_STATE)
        if not focus.executed:
            traversal.last_blocked = focus
            return _TabOutcome.BLOCKED
        data = focus.observation.data
        if data.get("is_body"):
            return _TabOutcome.TRAVERSAL_COMPLETE
        if _names_match(data.get("name"), name):
            return _TabOutcome.FOUND
        signature = (data.get("tag"), data.get("role"), data.get("name"))
        if signature in traversal.seen:
            return _TabOutcome.TRAVERSAL_COMPLETE
        traversal.seen.add(signature)
    return _TabOutcome.LIMIT


def _report_for_tab_outcome(outcome: _TabOutcome, traversal: _Traversal) -> PlannerReport:
    if outcome == _TabOutcome.BLOCKED:
        return _report_for_blocked(traversal.last_blocked)
    if outcome == _TabOutcome.LIMIT:
        return PlannerReport(StopReason.PLANNER_LIMIT)
    return PlannerReport(StopReason.TARGET_NOT_FOUND)


async def _activate_until_text_seen(handle: PlannerHandle, expected_text: str) -> PlannerReport:
    """Try Enter then Space; stop when the permitted snapshot shows ``expected_text``."""
    for key in _ACTIVATION_KEYS:
        pressed = await handle.act(ActionType.KEY_PRESS, key=key)
        if not pressed.executed:
            return _report_for_blocked(pressed)
        snapshot = await handle.act(ActionType.OBSERVE_ARIA_SNAPSHOT)
        if not snapshot.executed:
            return _report_for_blocked(snapshot)
        if expected_text.casefold() in snapshot.observation.text.casefold():
            return PlannerReport(StopReason.COMPLETED)
    return PlannerReport(StopReason.ACTIVATION_NO_EFFECT)


async def _capture_optional_evidence(handle: PlannerHandle) -> None:
    """Screenshot evidence only when the persona declares visual observation."""
    wanted = ActionType.OBSERVE_SCREENSHOT
    if wanted in handle.task.scope.permitted_actions and handle.persona_allows(wanted):
        await handle.act(wanted, rationale="Optional bounded local evidence")


async def run_navigation_plan(handle: PlannerHandle) -> PlannerReport:
    strategy: NavigationStrategy = handle.task.strategy
    await _low_vision_preamble(handle)
    traversal = _Traversal(seen=set())
    outcome = await _tab_to(handle, strategy.target_name, traversal)
    if outcome != _TabOutcome.FOUND:
        return _report_for_tab_outcome(outcome, traversal)
    report = await _activate_until_text_seen(handle, strategy.expected_heading)
    await _capture_optional_evidence(handle)
    return report


async def run_form_plan(handle: PlannerHandle) -> PlannerReport:
    strategy: FormStrategy = handle.task.strategy
    await _low_vision_preamble(handle)
    traversal = _Traversal(seen=set())
    for entry in strategy.entries:
        outcome = await _tab_to(handle, entry.field_name, traversal)
        if outcome != _TabOutcome.FOUND:
            return _report_for_tab_outcome(outcome, traversal)
        typed = await handle.act(ActionType.TEXT_ENTRY, text=entry.text,
                                 rationale="Predefined synthetic sample value")
        if not typed.executed:
            return _report_for_blocked(typed)
    outcome = await _tab_to(handle, strategy.submit_name, traversal)
    if outcome != _TabOutcome.FOUND:
        return _report_for_tab_outcome(outcome, traversal)
    report = await _activate_until_text_seen(handle, strategy.confirmation_text)
    await _capture_optional_evidence(handle)
    return report


async def run_retrieval_plan(handle: PlannerHandle) -> PlannerReport:
    strategy: RetrievalStrategy = handle.task.strategy
    snapshot = await handle.act(ActionType.OBSERVE_ARIA_SNAPSHOT)
    if not snapshot.executed:
        return _report_for_blocked(snapshot)
    value = extract_labeled_value(snapshot.observation.text, strategy.fact_label)
    await _capture_optional_evidence(handle)
    if value is None:
        return PlannerReport(StopReason.FACT_NOT_FOUND)
    return PlannerReport(StopReason.COMPLETED, claimed_answer=value)


def extract_labeled_value(snapshot_text: str, label: str) -> str | None:
    """Value of the ``definition`` that follows ``term: <label>`` in an aria snapshot."""
    lines = snapshot_text.splitlines()
    for index, line in enumerate(lines):
        term = _TERM_LINE.match(line)
        if term and _names_match(_strip_quotes(term.group(1)), label):
            return _next_definition(lines[index + 1:])
    return None


def _next_definition(lines: list[str]) -> str | None:
    for line in lines[:3]:
        definition = _DEFINITION_LINE.match(line)
        if definition:
            return _strip_quotes(definition.group(1))
    return None


def _strip_quotes(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
        return value[1:-1]
    return value


PLANNERS = {
    "navigation": run_navigation_plan,
    "synthetic_form": run_form_plan,
    "information_retrieval": run_retrieval_plan,
}
