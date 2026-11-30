"""Gemini ``generateContent`` adapter for one planning reply (uses the existing httpx).

The endpoint is a reviewed constant; only a pattern-checked model id is
substituted into it, so configuration cannot redirect requests elsewhere. The
request carries the trusted policy as ``systemInstruction``, the planner input as
the only user content, Gemini structured output (``responseMimeType`` +
``responseSchema``), and no tools. Thinking follows the configured model:
Gemini 2.5 Flash uses ``thinkingBudget`` 0, and Gemini 3.5 Flash-Lite uses
``thinkingLevel`` ``MINIMAL``. Where thinking shares the output cap, the request
keeps the reply budget and adds a reserve. Error bodies are never read or
echoed. There is no fallback model. Automated tests use ``httpx.MockTransport``.
"""
from __future__ import annotations

import json
import re

import httpx

from .provider import (
    PROVIDER_AUTH_FAILED,
    PROVIDER_BLOCKED_OUTPUT,
    PROVIDER_BLOCKED_PROMPT,
    PROVIDER_EMPTY_RESPONSE,
    PROVIDER_HTTP_ERROR,
    PROVIDER_MALFORMED_RESPONSE,
    PROVIDER_MODEL_NOT_FOUND,
    PROVIDER_OUTPUT_TRUNCATED,
    PROVIDER_RATE_LIMITED,
    PROVIDER_REQUEST_REJECTED,
    PROVIDER_RESPONSE_TOO_LARGE,
    PROVIDER_SERVER_ERROR,
    PROVIDER_TIMEOUT,
    PROVIDER_TOOL_CALL_REJECTED,
    PROVIDER_UNAVAILABLE,
    FailureKind,
    ProviderError,
    ProviderReply,
    ProviderRequest,
    ProviderUsage,
    bounded_token_count,
)

GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MODEL_ID_PATTERN = re.compile(r"[a-z0-9][a-z0-9.\-]{0,63}")
MAX_ENVELOPE_BYTES = 65_536
# Visible structured reply. Thinking tokens, when the model cannot disable them,
# are added on top so they do not consume this budget.
REPLY_TOKEN_BUDGET = 256
THINKING_TOKEN_RESERVE = 256
_BLOCKED_FINISH_REASONS = frozenset(
    {"SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "IMAGE_SAFETY", "LANGUAGE"}
)
_STATUS_ERRORS = {
    400: (PROVIDER_REQUEST_REJECTED, FailureKind.FATAL),
    401: (PROVIDER_AUTH_FAILED, FailureKind.FATAL),
    403: (PROVIDER_AUTH_FAILED, FailureKind.FATAL),
    404: (PROVIDER_MODEL_NOT_FOUND, FailureKind.FATAL),
    408: (PROVIDER_TIMEOUT, FailureKind.TRANSIENT),
    429: (PROVIDER_RATE_LIMITED, FailureKind.TRANSIENT),
}


def is_valid_model_id(model_id: object) -> bool:
    return isinstance(model_id, str) and MODEL_ID_PATTERN.fullmatch(model_id) is not None


def thinking_config(model_id: str) -> dict:
    """Thinking settings the configured model accepts. Never substitutes another model.

    Gemini 2.5 Flash and Flash-Lite accept ``thinkingBudget`` 0. Gemini 2.5 Pro
    cannot disable thinking; its minimum budget is 128. Gemini 3 models reject
    ``thinkingBudget`` 0 and take ``thinkingLevel`` instead. Anything else keeps
    the 2.5 Flash request so older explicit ids do not gain a new field.
    """
    if model_id == "gemini-2.5-pro" or model_id.startswith("gemini-2.5-pro-"):
        return {"thinkingBudget": 128}
    if model_id.startswith("gemini-3."):
        return {"thinkingLevel": "MINIMAL"}
    return {"thinkingBudget": 0}


def output_token_cap(model_id: str, reply_budget: int) -> int:
    """HTTP ``maxOutputTokens``, including a reserve when thinking shares that cap."""
    if not is_valid_model_id(model_id) or thinking_config(model_id).get("thinkingBudget") == 0:
        return reply_budget
    return reply_budget + THINKING_TOKEN_RESERVE


def text_generation_config(model_id: str, reply_budget: int, *, temperature: float, json_mime: bool) -> dict:
    """Generation settings for summary and persona calls. The model id is not changed."""
    config = {
        "temperature": temperature,
        "maxOutputTokens": output_token_cap(model_id, reply_budget),
    }
    if is_valid_model_id(model_id):
        config["thinkingConfig"] = thinking_config(model_id)
    if json_mime:
        config["responseMimeType"] = "application/json"
    return config


def visible_part_text(parts: object) -> str:
    """Join answer text. Thought parts are not treated as the answer."""
    if not isinstance(parts, list):
        return ""
    texts = []
    for part in parts:
        if not isinstance(part, dict) or part.get("thought") is True:
            continue
        if isinstance(part.get("text"), str):
            texts.append(part["text"])
    return "\n".join(texts).strip()


def to_gemini_schema(schema: dict) -> dict:
    """Convert the provider-neutral reply schema to Gemini's OpenAPI subset."""
    converted: dict = {}
    for name, value in schema.items():
        if name == "type":
            converted[name] = str(value).upper()
        elif name == "properties":
            converted[name] = {key: to_gemini_schema(sub) for key, sub in value.items()}
            converted["propertyOrdering"] = list(value)
        else:
            converted[name] = value
    return converted


class GeminiPlanningProvider:
    """One configured Gemini model. No fallback model, no tools, no streaming of partial text."""

    provider_id = "gemini"

    def __init__(self, api_key: str, model_id: str, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        if not is_valid_model_id(model_id):
            raise ValueError("invalid Gemini model id")
        if not isinstance(api_key, str) or not api_key.strip():
            raise ValueError("a Gemini API key is required")
        self._api_key = api_key.strip()
        self.model_id = model_id
        self._transport = transport

    def __repr__(self) -> str:
        return f"GeminiPlanningProvider(model_id={self.model_id!r})"

    @property
    def uses_default_transport(self) -> bool:
        """True only when requests would go to the real network (no injected test transport)."""
        return self._transport is None

    @property
    def endpoint(self) -> str:
        return GEMINI_ENDPOINT.format(model=self.model_id)

    async def complete(self, request: ProviderRequest) -> ProviderReply:
        try:
            raw = await self._post(request)
        except httpx.TimeoutException:
            raise ProviderError(PROVIDER_TIMEOUT, FailureKind.TRANSIENT) from None
        except httpx.TransportError:
            raise ProviderError(PROVIDER_UNAVAILABLE, FailureKind.TRANSIENT) from None
        except httpx.HTTPError:
            raise ProviderError(PROVIDER_HTTP_ERROR, FailureKind.FATAL) from None
        return reply_from_envelope(raw)

    async def _post(self, request: ProviderRequest) -> bytes:
        headers = {"x-goog-api-key": self._api_key, "Content-Type": "application/json"}
        timeout = httpx.Timeout(request.timeout_seconds)
        body = build_request_body(request, self.model_id)
        async with httpx.AsyncClient(transport=self._transport, timeout=timeout, follow_redirects=False) as client:
            async with client.stream("POST", self.endpoint, headers=headers, json=body) as response:
                raise_for_status(response.status_code)
                return await read_bounded(response, MAX_ENVELOPE_BYTES)


def build_request_body(request: ProviderRequest, model_id: str) -> dict:
    return {
        "systemInstruction": {"parts": [{"text": request.system_instruction}]},
        "contents": [{"role": "user", "parts": [{"text": request.payload_json}]}],
        "generationConfig": {
            "candidateCount": 1,
            "temperature": 0,
            "maxOutputTokens": output_token_cap(model_id, request.max_output_tokens),
            "responseMimeType": "application/json",
            "responseSchema": to_gemini_schema(dict(request.response_schema)),
            "thinkingConfig": thinking_config(model_id),
        },
    }


def raise_for_status(status_code: int) -> None:
    if status_code == 200:
        return
    if status_code in _STATUS_ERRORS:
        reason, kind = _STATUS_ERRORS[status_code]
        raise ProviderError(reason, kind)
    if 500 <= status_code < 600:
        raise ProviderError(PROVIDER_SERVER_ERROR, FailureKind.TRANSIENT)
    raise ProviderError(PROVIDER_HTTP_ERROR, FailureKind.FATAL)


async def read_bounded(response: httpx.Response, limit: int) -> bytes:
    chunks: list[bytes] = []
    size = 0
    async for chunk in response.aiter_bytes():
        size += len(chunk)
        if size > limit:
            raise ProviderError(PROVIDER_RESPONSE_TOO_LARGE, FailureKind.FATAL)
        chunks.append(chunk)
    return b"".join(chunks)


def reply_from_envelope(raw: bytes) -> ProviderReply:
    """Extract the single candidate's text and usage, mapping every abnormal shape to a code."""
    envelope = _json_object(raw)
    feedback = envelope.get("promptFeedback")
    if isinstance(feedback, dict) and feedback.get("blockReason"):
        raise ProviderError(PROVIDER_BLOCKED_PROMPT, FailureKind.FATAL)
    candidate = _first_candidate(envelope)
    finish = candidate.get("finishReason")
    if finish in _BLOCKED_FINISH_REASONS:
        raise ProviderError(PROVIDER_BLOCKED_OUTPUT, FailureKind.FATAL)
    text = _candidate_text(candidate)
    if finish == "MAX_TOKENS":
        raise ProviderError(PROVIDER_OUTPUT_TRUNCATED, FailureKind.INVALID_OUTPUT)
    if not text.strip():
        raise ProviderError(PROVIDER_EMPTY_RESPONSE, FailureKind.TRANSIENT)
    return ProviderReply(text=text, usage=parse_usage(envelope.get("usageMetadata")))


def _json_object(raw: bytes) -> dict:
    try:
        envelope = json.loads(raw)
    except (ValueError, RecursionError):
        raise ProviderError(PROVIDER_MALFORMED_RESPONSE, FailureKind.TRANSIENT) from None
    if not isinstance(envelope, dict):
        raise ProviderError(PROVIDER_MALFORMED_RESPONSE, FailureKind.TRANSIENT)
    return envelope


def _first_candidate(envelope: dict) -> dict:
    candidates = envelope.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise ProviderError(PROVIDER_EMPTY_RESPONSE, FailureKind.TRANSIENT)
    candidate = candidates[0]
    if not isinstance(candidate, dict):
        raise ProviderError(PROVIDER_MALFORMED_RESPONSE, FailureKind.TRANSIENT)
    return candidate


def _candidate_text(candidate: dict) -> str:
    content = candidate.get("content")
    parts = content.get("parts") if isinstance(content, dict) else None
    if parts is None:
        return ""
    if not isinstance(parts, list):
        raise ProviderError(PROVIDER_MALFORMED_RESPONSE, FailureKind.TRANSIENT)
    texts = []
    for part in parts:
        if not isinstance(part, dict):
            raise ProviderError(PROVIDER_MALFORMED_RESPONSE, FailureKind.TRANSIENT)
        if "functionCall" in part or "executableCode" in part:
            raise ProviderError(PROVIDER_TOOL_CALL_REJECTED, FailureKind.INVALID_OUTPUT)
        if part.get("thought") is True:
            continue  # reasoning text is never used or stored
        if isinstance(part.get("text"), str):
            texts.append(part["text"])
    return "".join(texts)


def parse_usage(metadata: object) -> ProviderUsage:
    if not isinstance(metadata, dict):
        return ProviderUsage()
    return ProviderUsage(
        input_tokens=bounded_token_count(metadata.get("promptTokenCount")),
        output_tokens=bounded_token_count(metadata.get("candidatesTokenCount")),
        total_tokens=bounded_token_count(metadata.get("totalTokenCount")),
        thoughts_tokens=bounded_token_count(metadata.get("thoughtsTokenCount")),
    )
