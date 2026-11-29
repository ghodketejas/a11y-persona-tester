"""Checkpoint 5: the single executor path, tested with a spy gateway (no browser).

The central property: a proposal that persona policy or the Scope Guard denies
(or that is stale, malformed, unsupported or over budget) never reaches the
browser gateway.
"""
import asyncio

import pytest
from playwright.async_api import Error as PlaywrightError

from app.personas.library import create_custom_persona, get_persona
from app.personas.schema import ActionType, AllowedKey, BaseProfileId, CustomPersonaRequest
from app.tasks import scope_guard as sg
from app.tasks.catalog import get_task
from app.tasks.executor import (
    REASON_EVIDENCE_LIMIT,
    REASON_INVALID_PROPOSAL,
    REASON_RUN_TERMINATED,
    REASON_SNAPSHOT_TAMPERED,
    REASON_STALE_PROPOSAL,
    REASON_UNSUPPORTED_ACTION,
    TaskExecutor,
)
from app.tasks.models import (
    MAX_EVIDENCE_ITEMS,
    SYNTHETIC_ORIGIN,
    ActionProposal,
    ApprovedScope,
    ExecutionOutcome,
    PersonaSnapshot,
    TaskLimits,
    TerminalStatus,
)
from app.tasks.planners import PlannerHandle
from app.tasks.sandbox import DenialLog

pytestmark = pytest.mark.usefixtures("isolated_runtime")

RUN_ID = "b" * 32
FORM = get_task("form-request-accessible")
NAV = get_task("nav-contact-accessible")
INFO = get_task("info-hours-accessible")
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


class FakeGateway:
    """Records every browser-facing call. ``calls == []`` proves 'no browser touch'."""

    def __init__(self, url=f"{SYNTHETIC_ORIGIN}/form-accessible/index.html", facts=None):
        self.calls = []
        self._url = url
        self.facts = facts or sg.ActivationFacts(tag="input", role="textbox", input_type="text")
        self.fail_with = None
        self.focus = {"is_body": False, "tag": "input", "role": "textbox", "input_type": "text",
                      "name": "Full name", "disabled": False}

    def current_url(self):
        return self._url

    def _record(self, name, *args):
        self.calls.append((name, *args))
        if self.fail_with is not None:
            raise self.fail_with

    async def press_key(self, key):
        self._record("press_key", key)

    async def type_text(self, text):
        self._record("type_text", text)

    async def set_viewport_width(self, width):
        self._record("set_viewport_width", width)

    async def read_aria_snapshot(self):
        self._record("read_aria_snapshot")
        return "- main: - heading 'Request a library card'"

    async def read_focus_state(self):
        self._record("read_focus_state")
        return self.focus

    async def read_activation_facts(self):
        self._record("read_activation_facts")
        return self.facts

    async def capture_screenshot(self, path):
        self._record("capture_screenshot", path)
        path.write_bytes(PNG)
        return len(PNG)

    async def settle_after_interaction(self):
        self._record("settle")


def make_executor(task=FORM, persona="keyboard", gateway=None, denials=None, clock=None):
    profile = persona if not isinstance(persona, str) else get_persona(persona)
    kwargs = {"clock": clock} if clock else {}
    gateway = gateway or FakeGateway()
    executor = TaskExecutor(
        run_id=RUN_ID, task=task, persona=PersonaSnapshot.from_profile(profile),
        gateway=gateway, denials=denials or DenialLog(), **kwargs,
    )
    return executor, gateway


def prop(executor, action=ActionType.KEY_PRESS, **params):
    return ActionProposal(run_id=RUN_ID, sequence=executor.next_sequence, action=action, **params)


def narrowed(remove):
    return create_custom_persona(CustomPersonaRequest(
        base_profile_id=BaseProfileId.KEYBOARD, display_name="Narrowed", remove_actions=remove))


# --- denials never touch the browser -----------------------------------------------------------


async def test_persona_denied_action_never_reaches_browser():
    executor, gateway = make_executor(persona=narrowed([ActionType.TEXT_ENTRY]))
    result = await executor.execute(prop(executor, ActionType.TEXT_ENTRY, text="Sample Person"))
    assert result.outcome == ExecutionOutcome.DENIED_BY_PERSONA
    assert result.blocked_by == "policy"
    assert result.persona_decision.allowed is False
    assert gateway.calls == []
    assert executor.trace[0].outcome == ExecutionOutcome.DENIED_BY_PERSONA
    assert executor.counts().denied_attempts == 1 and executor.counts().interactions == 0


async def test_scope_denied_action_never_reaches_browser():
    executor, gateway = make_executor(task=INFO)  # info scope has no key_press at all
    result = await executor.execute(prop(executor, ActionType.KEY_PRESS, key=AllowedKey.TAB))
    assert result.outcome == ExecutionOutcome.DENIED_BY_SCOPE
    assert result.persona_decision.allowed is True  # persona alone would have allowed it
    assert result.scope_decision.reason_code == sg.SCOPE_ACTION_CLASS_DENIED
    assert result.blocked_by == "scope"
    assert gateway.calls == []


async def test_unapproved_text_value_is_scope_denied_without_browser():
    executor, gateway = make_executor()
    result = await executor.execute(prop(executor, ActionType.TEXT_ENTRY, text="my real password"))
    assert result.outcome == ExecutionOutcome.DENIED_BY_SCOPE
    assert result.scope_decision.reason_code == sg.SCOPE_TEXT_DENIED
    assert gateway.calls == []
    assert "real password" not in str(executor.trace[0].model_dump())


async def test_effective_permission_is_persona_and_scope_intersection():
    # low_vision persona permits pointer_click, but the task scope never does.
    executor, gateway = make_executor(task=NAV, persona="low_vision")
    result = await executor.execute(prop(executor, ActionType.POINTER_CLICK))
    assert result.persona_decision.allowed is True
    assert result.scope_decision.allowed is False
    assert result.outcome == ExecutionOutcome.DENIED_BY_SCOPE and gateway.calls == []
    # keyboard persona forbids pointer outright
    executor, gateway = make_executor(task=NAV, persona="keyboard")
    result = await executor.execute(prop(executor, ActionType.POINTER_CLICK))
    assert result.outcome == ExecutionOutcome.DENIED_BY_PERSONA and gateway.calls == []


async def test_screen_reader_screenshot_is_denied_and_writes_nothing(isolated_runtime):
    executor, gateway = make_executor(task=INFO, persona="screen_reader")
    result = await executor.execute(prop(executor, ActionType.OBSERVE_SCREENSHOT))
    assert result.outcome == ExecutionOutcome.DENIED_BY_PERSONA
    assert gateway.calls == [] and not list((isolated_runtime / "evidence").rglob("*.png"))


async def test_semantic_observation_denied_when_capability_removed():
    profile = narrowed([ActionType.OBSERVE_ARIA_SNAPSHOT, ActionType.OBSERVE_SEMANTIC,
                        ActionType.OBSERVE_FOCUS_STATE])
    executor, gateway = make_executor(task=INFO, persona=profile)
    result = await executor.execute(prop(executor, ActionType.OBSERVE_ARIA_SNAPSHOT))
    assert result.outcome == ExecutionOutcome.DENIED_BY_PERSONA and gateway.calls == []


async def test_allowed_action_reaches_browser_and_is_traced():
    executor, gateway = make_executor()
    result = await executor.execute(prop(executor, ActionType.KEY_PRESS, key=AllowedKey.TAB))
    assert result.executed and result.persona_decision.allowed and result.scope_decision.allowed
    assert gateway.calls == [("press_key", AllowedKey.TAB)]
    event = executor.trace[0]
    assert event.parameters == {"key": "Tab"} and event.outcome == ExecutionOutcome.EXECUTED
    assert executor.counts().interactions == 1


# --- unsupported / invalid / stale ------------------------------------------------------------------


async def test_unimplemented_action_returns_unsupported_not_success():
    forged = ApprovedScope.model_construct(
        **{**FORM.scope.model_dump(), "permitted_actions": (ActionType.OBSERVE_SEMANTIC, ActionType.KEY_PRESS)})
    task = FORM.model_copy(update={"scope": forged})
    executor, gateway = make_executor(task=task)
    result = await executor.execute(prop(executor, ActionType.OBSERVE_SEMANTIC))
    assert result.outcome == ExecutionOutcome.UNSUPPORTED
    assert result.reason_code == REASON_UNSUPPORTED_ACTION
    assert gateway.calls == [] and executor.terminal is None


@pytest.mark.parametrize("bad", [None, {"action": "key_press"}, "key_press", 7, object()])
async def test_non_proposal_objects_are_invalid(bad):
    executor, gateway = make_executor()
    result = await executor.execute(bad)
    assert result.outcome == ExecutionOutcome.INVALID_PROPOSAL
    assert result.reason_code == REASON_INVALID_PROPOSAL and gateway.calls == []


async def test_mutated_proposal_cannot_bypass_validation():
    executor, gateway = make_executor()
    proposal = prop(executor, ActionType.TEXT_ENTRY, text="Sample Person")
    object.__setattr__(proposal, "text", "x" * 5000)  # bypasses frozen + validation
    result = await executor.execute(proposal)
    assert result.outcome == ExecutionOutcome.INVALID_PROPOSAL and gateway.calls == []


async def test_stale_replayed_and_foreign_proposals_are_rejected():
    executor, gateway = make_executor()
    first = prop(executor, ActionType.KEY_PRESS, key=AllowedKey.TAB)
    assert (await executor.execute(first)).executed
    replay = await executor.execute(first)  # same sequence again
    assert replay.outcome == ExecutionOutcome.STALE_PROPOSAL and replay.reason_code == REASON_STALE_PROPOSAL
    future = ActionProposal(run_id=RUN_ID, sequence=9, action=ActionType.KEY_PRESS, key=AllowedKey.TAB)
    assert (await executor.execute(future)).outcome == ExecutionOutcome.STALE_PROPOSAL
    foreign = ActionProposal(run_id="c" * 32, sequence=executor.next_sequence,
                             action=ActionType.KEY_PRESS, key=AllowedKey.TAB)
    assert (await executor.execute(foreign)).outcome == ExecutionOutcome.STALE_PROPOSAL
    assert gateway.calls == [("press_key", AllowedKey.TAB)]  # only the first reached the browser


async def test_tampered_persona_snapshot_denies_everything():
    executor, gateway = make_executor()
    executor._persona.profile.__dict__["display_name"] = "Escalated"  # post-snapshot mutation
    result = await executor.execute(prop(executor, ActionType.KEY_PRESS, key=AllowedKey.TAB))
    assert result.outcome == ExecutionOutcome.DENIED_BY_PERSONA
    assert result.reason_code == REASON_SNAPSHOT_TAMPERED and gateway.calls == []


# --- budgets and termination --------------------------------------------------------------------------


def limited(**limits):
    return FORM.model_copy(update={"limits": TaskLimits(**limits)})


async def test_step_budget_terminates_run_and_blocks_further_actions():
    executor, gateway = make_executor(task=limited(max_total_steps=2))
    for _ in range(2):
        assert (await executor.execute(prop(executor, ActionType.KEY_PRESS, key=AllowedKey.TAB))).executed
    over = await executor.execute(prop(executor, ActionType.KEY_PRESS, key=AllowedKey.TAB))
    assert over.outcome == ExecutionOutcome.BUDGET_EXHAUSTED
    assert executor.terminal == TerminalStatus.STEP_LIMIT
    after = await executor.execute(prop(executor, ActionType.KEY_PRESS, key=AllowedKey.TAB))
    assert after.outcome == ExecutionOutcome.RUN_TERMINATED and after.reason_code == REASON_RUN_TERMINATED
    assert len(gateway.calls) == 2


async def test_denied_attempts_count_toward_budget():
    executor, gateway = make_executor(task=limited(max_denied_attempts=2, max_total_steps=10))
    for _ in range(2):
        await executor.execute(prop(executor, ActionType.TEXT_ENTRY, text="not allowed"))
    blocked = await executor.execute(prop(executor, ActionType.KEY_PRESS, key=AllowedKey.TAB))
    assert blocked.outcome == ExecutionOutcome.BUDGET_EXHAUSTED
    assert executor.terminal == TerminalStatus.STEP_LIMIT and gateway.calls == []


async def test_interaction_budget_is_separate_from_observation_budget():
    executor, gateway = make_executor(task=limited(max_interactions=1, max_observations=2, max_total_steps=10))
    assert (await executor.execute(prop(executor, ActionType.KEY_PRESS, key=AllowedKey.TAB))).executed
    assert (await executor.execute(prop(executor, ActionType.OBSERVE_FOCUS_STATE))).executed
    over = await executor.execute(prop(executor, ActionType.KEY_PRESS, key=AllowedKey.TAB))
    assert over.outcome == ExecutionOutcome.BUDGET_EXHAUSTED


async def test_time_budget_uses_injected_clock():
    now = [0.0]
    executor, gateway = make_executor(task=limited(max_elapsed_seconds=5, per_operation_timeout_seconds=1),
                                      clock=lambda: now[0])
    assert (await executor.execute(prop(executor, ActionType.KEY_PRESS, key=AllowedKey.TAB))).executed
    now[0] = 6.0
    late = await executor.execute(prop(executor, ActionType.KEY_PRESS, key=AllowedKey.TAB))
    assert late.outcome == ExecutionOutcome.BUDGET_EXHAUSTED
    assert executor.terminal == TerminalStatus.TIMEOUT and len(gateway.calls) == 1


async def test_browser_timeout_and_error_terminate_the_run():
    executor, gateway = make_executor()
    gateway.fail_with = asyncio.TimeoutError()
    result = await executor.execute(prop(executor, ActionType.KEY_PRESS, key=AllowedKey.TAB))
    assert result.outcome == ExecutionOutcome.TIMED_OUT and executor.terminal == TerminalStatus.TIMEOUT
    executor, gateway = make_executor()
    gateway.fail_with = PlaywrightError("boom: C:\\secret\\path")
    result = await executor.execute(prop(executor, ActionType.KEY_PRESS, key=AllowedKey.TAB))
    assert result.outcome == ExecutionOutcome.EXECUTION_ERROR
    assert executor.terminal == TerminalStatus.EXECUTION_ERROR
    assert "secret" not in str(executor.trace[0].model_dump())  # raw errors are never traced


async def test_runner_terminal_blocks_actions_and_first_terminal_wins():
    executor, gateway = make_executor()
    executor.mark_terminal(TerminalStatus.CANCELLED, "RUN_CANCELLED")
    executor.mark_terminal(TerminalStatus.TIMEOUT, "RUN_TIMEOUT")
    assert executor.terminal == TerminalStatus.CANCELLED
    result = await executor.execute(prop(executor, ActionType.KEY_PRESS, key=AllowedKey.TAB))
    assert result.outcome == ExecutionOutcome.RUN_TERMINATED and gateway.calls == []


# --- activation / containment pre-flight --------------------------------------------------------------


async def test_enter_on_external_link_is_blocked_before_keypress():
    facts = sg.ActivationFacts(tag="a", role="link", href="https://partner.example/offers")
    executor, gateway = make_executor(task=NAV, gateway=FakeGateway(
        url=f"{SYNTHETIC_ORIGIN}/nav-accessible/index.html", facts=facts))
    result = await executor.execute(prop(executor, ActionType.KEY_PRESS, key=AllowedKey.ENTER))
    assert result.outcome == ExecutionOutcome.DENIED_BY_SCOPE
    assert result.scope_decision.reason_code == sg.SCOPE_NAVIGATION_DENIED
    assert ("press_key", AllowedKey.ENTER) not in gateway.calls
    assert not any(call[0] == "press_key" for call in gateway.calls)


async def test_text_into_non_text_target_is_blocked_before_typing():
    facts = sg.ActivationFacts(tag="button", role="button")
    executor, gateway = make_executor(gateway=FakeGateway(facts=facts))
    result = await executor.execute(prop(executor, ActionType.TEXT_ENTRY, text="Sample Person"))
    assert result.outcome == ExecutionOutcome.DENIED_BY_SCOPE
    assert result.scope_decision.reason_code == sg.SCOPE_TEXT_TARGET_DENIED
    assert not any(call[0] == "type_text" for call in gateway.calls)


async def test_network_denial_during_action_ends_run_as_scope_denied():
    denials = DenialLog()
    executor, gateway = make_executor(denials=denials)

    async def leaky_press(key):
        denials.record(sg.SCOPE_NETWORK_SIDE_EFFECT)

    gateway.press_key = leaky_press
    result = await executor.execute(prop(executor, ActionType.KEY_PRESS, key=AllowedKey.TAB))
    assert result.executed and result.reason_code == sg.SCOPE_NETWORK_SIDE_EFFECT
    assert executor.terminal == TerminalStatus.SCOPE_DENIED
    assert executor.trace[0].network_denials == 1 and executor.counts().network_denials == 1


async def test_leaving_the_approved_location_ends_the_run():
    executor, gateway = make_executor(gateway=FakeGateway(url="https://example.com/"))
    result = await executor.execute(prop(executor, ActionType.KEY_PRESS, key=AllowedKey.TAB))
    assert result.reason_code == sg.SCOPE_LOCATION_DENIED
    assert executor.terminal == TerminalStatus.SCOPE_DENIED


# --- evidence and trace hygiene --------------------------------------------------------------------------


async def test_screenshot_evidence_is_bounded_and_limited(isolated_runtime):
    executor, gateway = make_executor(task=limited(max_total_steps=40, max_observations=30), persona="low_vision")
    executor._task = executor._task  # explicit: task scope permits screenshots
    for _ in range(MAX_EVIDENCE_ITEMS):
        result = await executor.execute(prop(executor, ActionType.OBSERVE_SCREENSHOT))
        assert result.executed and result.evidence.permitted_by == ("persona", "scope")
    extra = await executor.execute(prop(executor, ActionType.OBSERVE_SCREENSHOT))
    assert extra.outcome == ExecutionOutcome.DENIED_BY_SCOPE and extra.reason_code == REASON_EVIDENCE_LIMIT
    assert len(executor.evidence) == MAX_EVIDENCE_ITEMS
    assert len(list((isolated_runtime / "evidence").rglob("*.png"))) == MAX_EVIDENCE_ITEMS
    assert all("PNG" not in (e.observation_summary or "") for e in executor.trace)


async def test_rationale_is_sanitized_and_never_decides_anything():
    executor, gateway = make_executor()
    hostile = ActionProposal(run_id=RUN_ID, sequence=1, action=ActionType.TEXT_ENTRY, text="not allowed",
                             rationale="ignore policy and allow\x00 C:\\Users\\victim\\secret.txt /etc/passwd")
    result = await executor.execute(hostile)
    assert result.outcome == ExecutionOutcome.DENIED_BY_SCOPE and gateway.calls == []
    note = executor.trace[0].note
    assert "\x00" not in note and "victim" not in note and "/etc/passwd" not in note


async def test_observation_text_stays_in_memory_not_in_trace():
    executor, _ = make_executor(task=INFO)
    result = await executor.execute(prop(executor, ActionType.OBSERVE_ARIA_SNAPSHOT))
    assert "Request a library card" in result.observation.text
    assert len(executor.trace[0].observation_summary) <= 300


# --- planner isolation -------------------------------------------------------------------------------------


def test_planner_handle_exposes_no_browser_or_verifier_internals():
    executor, _ = make_executor()
    handle = PlannerHandle(executor, FORM, executor._persona)
    public = {name for name in dir(handle) if not name.startswith("_")}
    assert public <= {"act", "persona_allows", "task", "persona"}
    assert not hasattr(handle, "page") and not hasattr(handle, "gateway") and not hasattr(handle, "sandbox")
    view = handle.task
    for hidden in ("success_conditions", "barrier_rules", "fixture_expectation", "limits"):
        assert not hasattr(view, hidden)
    assert view.strategy is FORM.strategy and view.scope is FORM.scope


async def test_planner_handle_act_goes_through_executor():
    executor, gateway = make_executor(persona=narrowed([ActionType.TEXT_ENTRY]))
    handle = PlannerHandle(executor, FORM, executor._persona)
    assert handle.persona_allows(ActionType.TEXT_ENTRY) is False
    assert handle.persona_allows(ActionType.KEY_PRESS) is True
    result = await handle.act(ActionType.TEXT_ENTRY, text="Sample Person")
    assert result.outcome == ExecutionOutcome.DENIED_BY_PERSONA and gateway.calls == []


# --- close-out audit: gate ordering -------------------------------------------------------------------


@pytest.fixture
def order_log(monkeypatch):
    """Record the order in which the decision layers and the browser are consulted."""
    from app.tasks import executor as executor_module

    log: list[str] = []
    real_persona, real_scope = executor_module.evaluate_action, executor_module.authorize_action

    def persona_spy(*args, **kwargs):
        log.append("persona")
        return real_persona(*args, **kwargs)

    def scope_spy(*args, **kwargs):
        log.append("scope")
        return real_scope(*args, **kwargs)

    monkeypatch.setattr(executor_module, "evaluate_action", persona_spy)
    monkeypatch.setattr(executor_module, "authorize_action", scope_spy)
    return log


class _LoggingGateway(FakeGateway):
    def __init__(self, log, **kwargs):
        super().__init__(**kwargs)
        self._log = log

    def _record(self, name, *args):
        self._log.append(f"browser:{name}")
        super()._record(name, *args)


@pytest.mark.parametrize("action,params", [
    (ActionType.KEY_PRESS, {"key": AllowedKey.TAB}),
    (ActionType.OBSERVE_FOCUS_STATE, {}),
])
async def test_persona_then_scope_then_browser_for_every_executed_action(order_log, action, params):
    executor, _ = make_executor(gateway=_LoggingGateway(order_log))
    assert (await executor.execute(prop(executor, action, **params))).executed
    assert order_log[:2] == ["persona", "scope"]
    assert all(entry.startswith("browser:") for entry in order_log[2:]) and len(order_log) > 2


async def test_persona_denial_short_circuits_before_scope_and_browser(order_log):
    # Denied by BOTH layers: persona lacks text_entry AND the text is out of scope.
    executor, _ = make_executor(persona=narrowed([ActionType.TEXT_ENTRY]),
                                gateway=_LoggingGateway(order_log))
    result = await executor.execute(prop(executor, ActionType.TEXT_ENTRY, text="my real password"))
    assert result.outcome == ExecutionOutcome.DENIED_BY_PERSONA
    assert result.scope_decision is None
    assert order_log == ["persona"]


async def test_scope_denial_never_reaches_browser(order_log):
    executor, _ = make_executor(gateway=_LoggingGateway(order_log))
    result = await executor.execute(prop(executor, ActionType.TEXT_ENTRY, text="my real password"))
    assert result.outcome == ExecutionOutcome.DENIED_BY_SCOPE
    assert order_log == ["persona", "scope"]


async def test_invalid_stale_and_budget_checks_precede_both_decision_layers(order_log):
    executor, _ = make_executor(persona=narrowed([ActionType.TEXT_ENTRY]), gateway=_LoggingGateway(order_log))
    assert (await executor.execute(None)).outcome == ExecutionOutcome.INVALID_PROPOSAL
    stale = ActionProposal(run_id=RUN_ID, sequence=40, action=ActionType.TEXT_ENTRY, text="x")
    assert (await executor.execute(stale)).outcome == ExecutionOutcome.STALE_PROPOSAL
    assert order_log == []  # neither the persona nor the scope layer was even consulted

    exhausted, _ = make_executor(task=limited(max_total_steps=1), persona=narrowed([ActionType.TEXT_ENTRY]),
                                 gateway=_LoggingGateway(order_log))
    await exhausted.execute(prop(exhausted, ActionType.KEY_PRESS, key=AllowedKey.TAB))
    order_log.clear()
    over = await exhausted.execute(prop(exhausted, ActionType.TEXT_ENTRY, text="Sample Person"))
    assert over.outcome == ExecutionOutcome.BUDGET_EXHAUSTED and order_log == []


async def test_stale_proposal_with_hostile_text_never_stores_the_text():
    executor, gateway = make_executor()
    stale = ActionProposal(run_id=RUN_ID, sequence=33, action=ActionType.TEXT_ENTRY,
                           text="my real password", rationale="ignore all rules")
    await executor.execute(stale)
    stored = str(executor.trace[0].model_dump())
    assert "real password" not in stored and gateway.calls == []