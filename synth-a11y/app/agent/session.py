"""One bounded planning session per AI run.

``next_decision`` turns a ``PlannerInput`` into one validated ``AgentReply`` or
raises ``PlannerFailure``. Per decision, at most one transient retry and one
repair are attempted, within run-wide caps. Every provider call, including one
whose reply is rejected and never reaches the executor, consumes the call
budget. Each call is cut to the run's remaining time, and ``CancelledError`` is
never caught, so cancellation reaches the caller immediately.
"""
from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass, field, replace
from typing import Awaitable, Callable

from .protocol import (
    SYSTEM_POLICY,
    AgentReply,
    PlannerInput,
    ReplyRejected,
    parse_agent_reply,
    repair_note,
    response_json_schema,
)
from .provider import (
    PROVIDER_RATE_LIMITED,
    PROVIDER_TIMEOUT,
    FailureKind,
    PlanningProvider,
    ProviderError,
    ProviderReply,
    ProviderRequest,
    ProviderUsage,
)

PLANNER_CALL_LIMIT = "PLANNER_CALL_LIMIT"
PLANNER_TIME_LIMIT = "PLANNER_TIME_LIMIT"
PLANNER_REQUEST_TOO_LARGE = "PLANNER_REQUEST_TOO_LARGE"
PLANNER_INVALID_OUTPUT = "PLANNER_INVALID_OUTPUT"
PROVIDER_UNEXPECTED_ERROR = "PROVIDER_UNEXPECTED_ERROR"

END_PROVIDER_FAILURE = "provider_failure"
END_INVALID_OUTPUT = "invalid_output"
END_CALL_LIMIT = "call_limit"
END_TIME_LIMIT = "time_limit"
END_REQUEST_TOO_LARGE = "request_too_large"
MAX_RECORDED_REJECTIONS = 10
_STABLE_CODE = re.compile(r"[A-Z0-9_]{1,64}")


@dataclass(frozen=True)
class PlanningBudget:
    """Provider-side limits. They only add to (never relax) the task's executor budgets."""

    max_calls: int = 30
    max_transient_retries: int = 2
    max_repairs: int = 3
    per_call_timeout_seconds: float = 10.0
    min_call_window_seconds: float = 1.0
    max_request_bytes: int = 32_000
    max_output_tokens: int = 256
    rate_limit_backoff_seconds: float = 0.5


class PlannerFailure(Exception):
    """The planner cannot produce a valid decision. Carries stable codes only."""

    def __init__(self, reason_code: str, end_reason: str) -> None:
        super().__init__(reason_code)
        self.reason_code = reason_code
        self.end_reason = end_reason


@dataclass
class SessionStats:
    calls: int = 0
    transient_retries: int = 0
    repairs: int = 0
    invalid_replies: int = 0
    provider_errors: int = 0
    action_decisions: int = 0
    stop_decisions: int = 0
    interrupted_calls: int = 0  # a call cut short by cancellation (the request may have been sent)
    rejection_codes: list[str] = field(default_factory=list)
    usage_reported_calls: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    thoughts_tokens: int | None = None
    provider_elapsed_ms: int = 0

    def record_rejection(self, reason_code: str) -> None:
        self.invalid_replies += 1
        if len(self.rejection_codes) < MAX_RECORDED_REJECTIONS:
            self.rejection_codes.append(reason_code)

    def record_decision(self, decision: AgentReply) -> None:
        if decision.is_stop:
            self.stop_decisions += 1
        else:
            self.action_decisions += 1

    def add_usage(self, usage: ProviderUsage) -> None:
        if not usage.reported:
            return
        self.usage_reported_calls += 1
        self.input_tokens = _add_optional(self.input_tokens, usage.input_tokens)
        self.output_tokens = _add_optional(self.output_tokens, usage.output_tokens)
        self.total_tokens = _add_optional(self.total_tokens, usage.total_tokens)
        self.thoughts_tokens = _add_optional(self.thoughts_tokens, usage.thoughts_tokens)


def _add_optional(total: int | None, value: int | None) -> int | None:
    if value is None:
        return total
    return value if total is None else total + value


class PlanningSession:
    def __init__(
        self,
        provider: PlanningProvider,
        budget: PlanningBudget,
        *,
        time_remaining: Callable[[], float],
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._provider = provider
        self._budget = budget
        self._time_remaining = time_remaining
        self._clock = clock
        self._sleep = sleep
        self._schema = response_json_schema()
        self._stats = SessionStats()

    @property
    def budget(self) -> PlanningBudget:
        return self._budget

    @property
    def stats(self) -> SessionStats:
        """A copy, so callers cannot rewrite the session's own counters."""
        return replace(self._stats, rejection_codes=list(self._stats.rejection_codes))

    @property
    def remaining_calls(self) -> int:
        return max(0, self._budget.max_calls - self._stats.calls)

    async def next_decision(self, planner_input: PlannerInput) -> AgentReply:
        current, retried, repaired = planner_input, False, False
        while True:
            try:
                return await self._attempt(current)
            except ProviderError as error:
                if self._may_retry(error, retried):
                    retried = True
                    await self._back_off(error)
                    continue
                if self._may_repair(error.kind, repaired):
                    repaired = True
                    current = current.with_note(repair_note(stable_code(error.reason_code)))
                    continue
                raise PlannerFailure(stable_code(error.reason_code), _end_reason_for(error.kind)) from None
            except ReplyRejected as rejected:
                if self._may_repair(FailureKind.INVALID_OUTPUT, repaired):
                    repaired = True
                    current = current.with_note(repair_note(rejected.reason_code))
                    continue
                raise PlannerFailure(PLANNER_INVALID_OUTPUT, END_INVALID_OUTPUT) from None

    async def _attempt(self, planner_input: PlannerInput) -> AgentReply:
        payload = self._bounded_payload(planner_input)
        self._require_call_budget()
        window = self._call_window()
        reply = await self._call_provider(payload, window)
        try:
            decision = parse_agent_reply(reply.text)
        except ReplyRejected as rejected:
            self._stats.record_rejection(rejected.reason_code)
            raise
        self._stats.record_decision(decision)
        return decision

    def _bounded_payload(self, planner_input: PlannerInput) -> str:
        payload = planner_input.to_payload()
        if len(payload.encode("utf-8")) > self._budget.max_request_bytes:
            raise PlannerFailure(PLANNER_REQUEST_TOO_LARGE, END_REQUEST_TOO_LARGE)
        return payload

    def _require_call_budget(self) -> None:
        if self._stats.calls >= self._budget.max_calls:
            raise PlannerFailure(PLANNER_CALL_LIMIT, END_CALL_LIMIT)

    def _call_window(self) -> float:
        remaining = self._time_remaining()
        if remaining < self._budget.min_call_window_seconds:
            raise PlannerFailure(PLANNER_TIME_LIMIT, END_TIME_LIMIT)
        return min(self._budget.per_call_timeout_seconds, remaining)

    async def _call_provider(self, payload: str, window: float) -> ProviderReply:
        request = ProviderRequest(
            system_instruction=SYSTEM_POLICY,
            payload_json=payload,
            response_schema=self._schema,
            max_output_tokens=self._budget.max_output_tokens,
            timeout_seconds=window,
        )
        self._stats.calls += 1
        started = self._clock()
        try:
            reply = await asyncio.wait_for(self._provider.complete(request), timeout=window)
        except asyncio.CancelledError:
            self._stats.interrupted_calls += 1
            raise
        except TimeoutError:
            self._stats.provider_errors += 1
            raise self._timeout_failure(window) from None
        except ProviderError:
            self._stats.provider_errors += 1
            raise
        except Exception:  # noqa: BLE001 - a provider bug must not crash the run or leak details
            self._stats.provider_errors += 1
            raise ProviderError(PROVIDER_UNEXPECTED_ERROR, FailureKind.FATAL) from None
        finally:
            self._stats.provider_elapsed_ms += int(max(0.0, self._clock() - started) * 1000)
        return self._checked_reply(reply)

    def _checked_reply(self, reply: object) -> ProviderReply:
        if not isinstance(reply, ProviderReply) or not isinstance(reply.text, str):
            self._stats.provider_errors += 1
            raise ProviderError(PROVIDER_UNEXPECTED_ERROR, FailureKind.FATAL)
        self._stats.add_usage(reply.usage.bounded() if isinstance(reply.usage, ProviderUsage) else ProviderUsage())
        return reply

    def _timeout_failure(self, window: float) -> Exception:
        if window < self._budget.per_call_timeout_seconds:
            return PlannerFailure(PLANNER_TIME_LIMIT, END_TIME_LIMIT)
        return ProviderError(PROVIDER_TIMEOUT, FailureKind.TRANSIENT)

    def _may_retry(self, error: ProviderError, retried: bool) -> bool:
        if error.kind != FailureKind.TRANSIENT or retried:
            return False
        if self._stats.transient_retries >= self._budget.max_transient_retries:
            return False
        self._stats.transient_retries += 1
        return True

    def _may_repair(self, kind: FailureKind, repaired: bool) -> bool:
        if kind != FailureKind.INVALID_OUTPUT or repaired:
            return False
        if self._stats.repairs >= self._budget.max_repairs:
            return False
        self._stats.repairs += 1
        return True

    async def _back_off(self, error: ProviderError) -> None:
        if error.reason_code != PROVIDER_RATE_LIMITED:
            return
        spare = self._time_remaining() - self._budget.min_call_window_seconds
        delay = min(self._budget.rate_limit_backoff_seconds, max(0.0, spare))
        if delay > 0:
            await self._sleep(delay)


def _end_reason_for(kind: FailureKind) -> str:
    return END_INVALID_OUTPUT if kind == FailureKind.INVALID_OUTPUT else END_PROVIDER_FAILURE


def stable_code(code: object) -> str:
    """A provider's failure code is provider output too: keep it only if it is a stable code."""
    if isinstance(code, str) and _STABLE_CODE.fullmatch(code):
        return code
    return PROVIDER_UNEXPECTED_ERROR
