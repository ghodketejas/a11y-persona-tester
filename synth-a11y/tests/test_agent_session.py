"""Checkpoint 6: the planning session's single, bounded retry/repair policy (mock providers only)."""
import asyncio

import pytest

from ai_fakes import HangingProvider, ScriptedProvider, action, stop
from app.agent import protocol, provider as p
from app.agent.protocol import PermittedActions, PersonaBrief, PlannerInput, Progress, TaskBrief
from app.agent.session import (
    END_CALL_LIMIT,
    END_INVALID_OUTPUT,
    END_PROVIDER_FAILURE,
    END_REQUEST_TOO_LARGE,
    END_TIME_LIMIT,
    PLANNER_CALL_LIMIT,
    PLANNER_INVALID_OUTPUT,
    PLANNER_REQUEST_TOO_LARGE,
    PLANNER_TIME_LIMIT,
    PROVIDER_UNEXPECTED_ERROR,
    PlannerFailure,
    PlanningBudget,
    PlanningSession,
)
from app.personas.schema import ActionType, AllowedKey


def planner_input(notes=()) -> PlannerInput:
    return PlannerInput(
        task=TaskBrief(kind="navigation", goal="Reach the Contact page.", destination_label="Contact"),
        persona=PersonaBrief(base_profile="keyboard", custom_profile=False, summary="Keyboard-only profile."),
        permitted=PermittedActions(actions=(ActionType.KEY_PRESS, ActionType.OBSERVE_FOCUS_STATE),
                                   keys=(AllowedKey.TAB, AllowedKey.ENTER)),
        progress=Progress(next_step=1, remaining_total_steps=40, remaining_interactions=25,
                          remaining_observations=30, remaining_denied_attempts=4, remaining_planner_calls=30,
                          seconds_remaining=20),
        planner_notes=notes,
    )


def session(provider, budget=None, remaining=20.0, sleeps=None):
    async def fake_sleep(seconds):
        (sleeps if sleeps is not None else []).append(seconds)

    return PlanningSession(provider, budget or PlanningBudget(), time_remaining=lambda: remaining, sleep=fake_sleep)


def transient(code=p.PROVIDER_SERVER_ERROR):
    return p.ProviderError(code, p.FailureKind.TRANSIENT)


def fatal(code=p.PROVIDER_AUTH_FAILED):
    return p.ProviderError(code, p.FailureKind.FATAL)


def consistent(stats) -> bool:
    return stats.calls == (stats.action_decisions + stats.stop_decisions + stats.invalid_replies
                           + stats.provider_errors + stats.interrupted_calls)


async def test_valid_action_on_first_call():
    provider = ScriptedProvider([action("key_press", key="Tab")],
                                usage=p.ProviderUsage(input_tokens=10, output_tokens=2, total_tokens=12))
    planning = session(provider)
    decision = await planning.next_decision(planner_input())
    assert decision.key is AllowedKey.TAB
    stats = planning.stats
    assert (stats.calls, stats.action_decisions, stats.repairs, stats.transient_retries) == (1, 1, 0, 0)
    assert (stats.input_tokens, stats.output_tokens, stats.total_tokens, stats.usage_reported_calls) == (10, 2, 12, 1)
    assert consistent(stats)


async def test_request_carries_trusted_policy_schema_and_limits():
    provider = ScriptedProvider([stop("task_completed")])
    await session(provider).next_decision(planner_input())
    sent = provider.requests[0]
    assert sent.system_instruction == protocol.SYSTEM_POLICY
    assert sent.response_schema == protocol.response_json_schema()
    assert sent.max_output_tokens == PlanningBudget().max_output_tokens
    assert sent.timeout_seconds == PlanningBudget().per_call_timeout_seconds


async def test_one_repair_after_an_invalid_reply_then_success():
    provider = ScriptedProvider(['{"kind": "action", "action": "pointer_click"}', action("observe_focus_state")])
    planning = session(provider)
    decision = await planning.next_decision(planner_input())
    assert decision.action == "observe_focus_state"
    stats = planning.stats
    assert (stats.calls, stats.invalid_replies, stats.repairs) == (2, 1, 1)
    assert stats.rejection_codes == ["REPLY_UNSUPPORTED_ACTION"]
    repaired_payload = provider.payloads[1]
    assert repaired_payload["planner_notes"] == [protocol.repair_note("REPLY_UNSUPPORTED_ACTION")]
    assert "pointer_click" not in provider.requests[1].payload_json  # the bad reply is never echoed back
    assert consistent(stats)


async def test_two_invalid_replies_for_one_decision_end_the_planner():
    provider = ScriptedProvider(["not json", '{"kind": "stop", "stop_reason": "nope"}', stop("task_completed")])
    planning = session(provider)
    with pytest.raises(PlannerFailure) as info:
        await planning.next_decision(planner_input())
    assert (info.value.reason_code, info.value.end_reason) == (PLANNER_INVALID_OUTPUT, END_INVALID_OUTPUT)
    assert planning.stats.calls == 2 and len(provider.requests) == 2 and consistent(planning.stats)


async def test_run_wide_repair_cap_applies_across_decisions():
    budget = PlanningBudget(max_repairs=1)
    provider = ScriptedProvider(["bad", action("observe_focus_state"), "bad again", action("observe_focus_state")])
    planning = session(provider, budget)
    await planning.next_decision(planner_input())
    with pytest.raises(PlannerFailure) as info:
        await planning.next_decision(planner_input())
    assert info.value.end_reason == END_INVALID_OUTPUT and planning.stats.repairs == 1


async def test_one_transient_retry_then_success():
    provider = ScriptedProvider([transient(), stop("task_completed")])
    planning = session(provider)
    assert (await planning.next_decision(planner_input())).is_stop
    assert (planning.stats.calls, planning.stats.transient_retries, planning.stats.provider_errors) == (2, 1, 1)


async def test_transient_failure_twice_for_one_decision_is_a_provider_failure():
    provider = ScriptedProvider([transient(), transient(), stop("task_completed")])
    planning = session(provider)
    with pytest.raises(PlannerFailure) as info:
        await planning.next_decision(planner_input())
    assert (info.value.reason_code, info.value.end_reason) == (p.PROVIDER_SERVER_ERROR, END_PROVIDER_FAILURE)
    assert planning.stats.calls == 2


@pytest.mark.parametrize("code", [p.PROVIDER_AUTH_FAILED, p.PROVIDER_BLOCKED_OUTPUT, p.PROVIDER_MODEL_NOT_FOUND,
                                  p.PROVIDER_REQUEST_REJECTED, p.PROVIDER_BLOCKED_PROMPT])
async def test_fatal_provider_errors_are_never_retried(code):
    provider = ScriptedProvider([fatal(code), stop("task_completed")])
    planning = session(provider)
    with pytest.raises(PlannerFailure) as info:
        await planning.next_decision(planner_input())
    assert info.value.reason_code == code and planning.stats.calls == 1


async def test_truncated_output_is_repaired_once():
    provider = ScriptedProvider([p.ProviderError(p.PROVIDER_OUTPUT_TRUNCATED, p.FailureKind.INVALID_OUTPUT),
                                 action("observe_focus_state")])
    planning = session(provider)
    assert (await planning.next_decision(planner_input())).action == "observe_focus_state"
    assert planning.stats.repairs == 1


async def test_rate_limit_backoff_is_bounded_and_never_unbounded():
    sleeps = []
    provider = ScriptedProvider([transient(p.PROVIDER_RATE_LIMITED), stop("task_completed")])
    planning = session(provider, sleeps=sleeps)
    await planning.next_decision(planner_input())
    assert sleeps == [PlanningBudget().rate_limit_backoff_seconds]
    sleeps.clear()
    tight = session(ScriptedProvider([transient(p.PROVIDER_RATE_LIMITED), stop("task_completed")]),
                    remaining=1.2, sleeps=sleeps)
    await tight.next_decision(planner_input())
    assert sleeps and sleeps[0] <= 0.2 + 1e-9  # backoff never eats the last call window


async def test_call_budget_counts_rejected_replies_and_stops_the_planner():
    budget = PlanningBudget(max_calls=3)
    provider = ScriptedProvider(["bad", action("observe_focus_state"), action("observe_focus_state"),
                                 action("observe_focus_state")])
    planning = session(provider, budget)
    await planning.next_decision(planner_input())  # 2 calls (one rejected)
    await planning.next_decision(planner_input())  # 3rd call
    with pytest.raises(PlannerFailure) as info:
        await planning.next_decision(planner_input())
    assert (info.value.reason_code, info.value.end_reason) == (PLANNER_CALL_LIMIT, END_CALL_LIMIT)
    assert planning.stats.calls == 3 and planning.remaining_calls == 0


async def test_no_call_is_made_without_enough_run_time():
    provider = ScriptedProvider([stop("task_completed")])
    planning = session(provider, remaining=0.5)
    with pytest.raises(PlannerFailure) as info:
        await planning.next_decision(planner_input())
    assert (info.value.reason_code, info.value.end_reason) == (PLANNER_TIME_LIMIT, END_TIME_LIMIT)
    assert provider.requests == []


async def test_calls_are_cut_to_the_remaining_run_time():
    provider = HangingProvider()
    budget = PlanningBudget(min_call_window_seconds=0.01)
    planning = PlanningSession(provider, budget, time_remaining=lambda: 0.05)
    with pytest.raises(PlannerFailure) as info:
        await planning.next_decision(planner_input())
    assert info.value.reason_code == PLANNER_TIME_LIMIT and provider.cancelled
    assert provider.requests[0].timeout_seconds == pytest.approx(0.05)
    assert planning.stats.transient_retries == 0  # no retry when the run itself is out of time


async def test_a_hung_call_at_full_window_is_a_provider_timeout_with_one_retry():
    provider = HangingProvider()
    budget = PlanningBudget(per_call_timeout_seconds=0.05, min_call_window_seconds=0.01)
    planning = PlanningSession(provider, budget, time_remaining=lambda: 10.0)
    with pytest.raises(PlannerFailure) as info:
        await planning.next_decision(planner_input())
    assert (info.value.reason_code, info.value.end_reason) == (p.PROVIDER_TIMEOUT, END_PROVIDER_FAILURE)
    assert planning.stats.calls == 2 and planning.stats.transient_retries == 1


async def test_oversized_request_is_refused_before_any_call():
    provider = ScriptedProvider([stop("task_completed")])
    planning = session(provider, PlanningBudget(max_request_bytes=200))
    with pytest.raises(PlannerFailure) as info:
        await planning.next_decision(planner_input())
    assert (info.value.reason_code, info.value.end_reason) == (PLANNER_REQUEST_TOO_LARGE, END_REQUEST_TOO_LARGE)
    assert provider.requests == []


async def test_unexpected_provider_exceptions_become_a_sanitized_code():
    provider = ScriptedProvider([RuntimeError("C:\\Users\\someone\\secret.txt leaked")])
    planning = session(provider)
    with pytest.raises(PlannerFailure) as info:
        await planning.next_decision(planner_input())
    assert info.value.reason_code == PROVIDER_UNEXPECTED_ERROR and "secret" not in str(info.value)


async def test_non_reply_objects_from_a_provider_are_rejected():
    class Weird(ScriptedProvider):
        async def respond(self, payload, request):
            return {"text": stop("task_completed")}

    planning = session(Weird([]))
    with pytest.raises(PlannerFailure) as info:
        await planning.next_decision(planner_input())
    assert info.value.reason_code == PROVIDER_UNEXPECTED_ERROR and consistent(planning.stats)


async def test_cancellation_during_a_provider_call_propagates_without_retry():
    provider = HangingProvider()
    planning = PlanningSession(provider, PlanningBudget(), time_remaining=lambda: 20.0)
    task = asyncio.create_task(planning.next_decision(planner_input()))
    await asyncio.wait_for(provider.entered.wait(), timeout=5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert provider.cancelled and len(provider.requests) == 1 and planning.stats.transient_retries == 0
    assert planning.stats.interrupted_calls == 1 and consistent(planning.stats)


@pytest.mark.parametrize("code", ["rate-limited (retry later)", "lowercase_code", "X" * 65, "", None, 42])
async def test_unstable_provider_error_codes_are_replaced_by_a_stable_code(code):
    planning = session(ScriptedProvider([p.ProviderError(code, p.FailureKind.FATAL)]))
    with pytest.raises(PlannerFailure) as info:
        await planning.next_decision(planner_input())
    assert info.value.reason_code == PROVIDER_UNEXPECTED_ERROR


async def test_repair_note_never_echoes_an_unstable_provider_code():
    provider = ScriptedProvider([p.ProviderError("see https://evil.invalid/x", p.FailureKind.INVALID_OUTPUT),
                                 stop("task_completed")])
    await session(provider).next_decision(planner_input())
    assert provider.payloads[1]["planner_notes"] == [protocol.repair_note(PROVIDER_UNEXPECTED_ERROR)]


@pytest.mark.parametrize("usage", [
    p.ProviderUsage(input_tokens=-5),
    p.ProviderUsage(output_tokens=True),
    p.ProviderUsage(total_tokens=10 ** 30),
    p.ProviderUsage(input_tokens=1.5),
    p.ProviderUsage(input_tokens="812"),
])
async def test_implausible_usage_is_treated_as_not_reported(usage):
    planning = session(ScriptedProvider([stop("task_completed")], usage=usage))
    await planning.next_decision(planner_input())
    stats = planning.stats
    assert (stats.input_tokens, stats.output_tokens, stats.total_tokens, stats.usage_reported_calls) == (
        None, None, None, 0)


async def test_reply_with_malformed_unicode_is_rejected_then_repaired_once():
    bad = '{"kind": "stop", "stop_reason": "answer_found", "answer": "Sat \ud800"}'
    planning = session(ScriptedProvider([bad, bad]))
    with pytest.raises(PlannerFailure) as info:
        await planning.next_decision(planner_input())
    assert info.value.reason_code == PLANNER_INVALID_OUTPUT
    assert planning.stats.rejection_codes == ["REPLY_INVALID_UNICODE", "REPLY_INVALID_UNICODE"]


async def test_stats_are_a_copy():
    planning = session(ScriptedProvider(["bad", stop("task_completed")]))
    await planning.next_decision(planner_input())
    copy = planning.stats
    copy.calls = 99
    copy.rejection_codes.append("FORGED")
    assert planning.stats.calls == 2 and planning.stats.rejection_codes == ["REPLY_NOT_JSON"]
