"""Provider-agnostic interface for one planning response.

A provider receives only a frozen ``ProviderRequest`` (trusted policy text, the
serialized ``PlannerInput`` and output limits) and returns a ``ProviderReply``
(reply text plus provider-reported token usage). It is never given a browser,
executor, callback, database handle, environment, fixture source or selector,
and nothing it returns is executed.

Failures are ``ProviderError`` values with a stable, sanitized reason code and a
category that the planning session uses for its single bounded retry/repair
policy. Raw provider bodies are never attached to errors.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Mapping, Protocol

PROVIDER_TIMEOUT = "PROVIDER_TIMEOUT"
PROVIDER_UNAVAILABLE = "PROVIDER_UNAVAILABLE"
PROVIDER_AUTH_FAILED = "PROVIDER_AUTH_FAILED"
PROVIDER_RATE_LIMITED = "PROVIDER_RATE_LIMITED"
PROVIDER_REQUEST_REJECTED = "PROVIDER_REQUEST_REJECTED"
PROVIDER_MODEL_NOT_FOUND = "PROVIDER_MODEL_NOT_FOUND"
PROVIDER_SERVER_ERROR = "PROVIDER_SERVER_ERROR"
PROVIDER_HTTP_ERROR = "PROVIDER_HTTP_ERROR"
PROVIDER_MALFORMED_RESPONSE = "PROVIDER_MALFORMED_RESPONSE"
PROVIDER_RESPONSE_TOO_LARGE = "PROVIDER_RESPONSE_TOO_LARGE"
PROVIDER_EMPTY_RESPONSE = "PROVIDER_EMPTY_RESPONSE"
PROVIDER_BLOCKED_PROMPT = "PROVIDER_BLOCKED_PROMPT"
PROVIDER_BLOCKED_OUTPUT = "PROVIDER_BLOCKED_OUTPUT"
PROVIDER_OUTPUT_TRUNCATED = "PROVIDER_OUTPUT_TRUNCATED"
PROVIDER_TOOL_CALL_REJECTED = "PROVIDER_TOOL_CALL_REJECTED"
MAX_REPORTED_TOKENS = 10_000_000


class FailureKind(str, Enum):
    TRANSIENT = "transient"  # may be retried once
    INVALID_OUTPUT = "invalid_output"  # may be repaired once
    FATAL = "fatal"  # never retried


class ProviderError(Exception):
    def __init__(self, reason_code: str, kind: FailureKind) -> None:
        super().__init__(reason_code)
        self.reason_code = reason_code
        self.kind = kind


@dataclass(frozen=True)
class ProviderRequest:
    system_instruction: str
    payload_json: str
    response_schema: Mapping[str, object]
    max_output_tokens: int
    timeout_seconds: float


@dataclass(frozen=True)
class ProviderUsage:
    """Token counts exactly as reported by the provider; ``None`` means not reported."""

    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    thoughts_tokens: int | None = None

    @property
    def reported(self) -> bool:
        return any(
            value is not None
            for value in (self.input_tokens, self.output_tokens, self.total_tokens, self.thoughts_tokens)
        )

    def bounded(self) -> ProviderUsage:
        """The same counts with any implausible value (negative, bool, huge, non-int) treated as not reported."""
        return ProviderUsage(
            input_tokens=bounded_token_count(self.input_tokens),
            output_tokens=bounded_token_count(self.output_tokens),
            total_tokens=bounded_token_count(self.total_tokens),
            thoughts_tokens=bounded_token_count(self.thoughts_tokens),
        )


def bounded_token_count(value: object) -> int | None:
    if type(value) is int and 0 <= value <= MAX_REPORTED_TOKENS:
        return value
    return None


@dataclass(frozen=True)
class ProviderReply:
    text: str
    usage: ProviderUsage = field(default_factory=ProviderUsage)


class PlanningProvider(Protocol):
    """One configured model endpoint. Implementations must not fall back to another model."""

    provider_id: str
    model_id: str

    async def complete(self, request: ProviderRequest) -> ProviderReply:
        """Return one reply for ``request`` or raise ``ProviderError``."""
