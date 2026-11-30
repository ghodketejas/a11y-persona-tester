"""Checkpoint 6: Gemini adapter and AI planner configuration, against a mocked transport only.

No test here makes a network call: every provider is built with an
``httpx.MockTransport``. The response shapes follow the documented
``generateContent`` format; live behaviour is not verified by these tests.
"""
import asyncio
import json

import httpx
import pytest

from app.agent import config, provider as p
from app.agent.gemini import (
    GEMINI_ENDPOINT,
    MAX_ENVELOPE_BYTES,
    THINKING_TOKEN_RESERVE,
    GeminiPlanningProvider,
    is_valid_model_id,
    output_token_cap,
    thinking_config,
    to_gemini_schema,
)
from app.agent.protocol import SYSTEM_POLICY, response_json_schema

KEY = "test-key-should-never-leak-0123456789"
MODEL = "gemini-2.5-flash"


def request(timeout=5.0, payload='{"protocol_version":"1.0"}'):
    return p.ProviderRequest(
        system_instruction=SYSTEM_POLICY,
        payload_json=payload,
        response_schema=response_json_schema(),
        max_output_tokens=256,
        timeout_seconds=timeout,
    )


def envelope(text='{"kind":"stop","stop_reason":"task_completed"}', finish="STOP", usage=True, **extra):
    body = {"candidates": [{"content": {"role": "model", "parts": [{"text": text}]}, "finishReason": finish}],
            "modelVersion": MODEL}
    if usage:
        body["usageMetadata"] = {"promptTokenCount": 812, "candidatesTokenCount": 14, "totalTokenCount": 826}
    body.update(extra)
    return body


class Recorder:
    def __init__(self, respond):
        self.respond = respond
        self.requests = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.requests.append(req)
        return self.respond(req)


def make_provider(respond):
    recorder = Recorder(respond)
    return GeminiPlanningProvider(KEY, MODEL, transport=httpx.MockTransport(recorder)), recorder


async def test_request_targets_the_reviewed_endpoint_with_structured_output_and_no_tools():
    provider, recorder = make_provider(lambda req: httpx.Response(200, json=envelope()))
    reply = await provider.complete(request())
    assert reply.text == '{"kind":"stop","stop_reason":"task_completed"}'
    sent = recorder.requests[0]
    assert sent.method == "POST"
    assert str(sent.url) == GEMINI_ENDPOINT.format(model=MODEL)
    assert sent.headers["x-goog-api-key"] == KEY
    body = json.loads(sent.content)
    assert set(body) == {"systemInstruction", "contents", "generationConfig"}  # no tools / toolConfig
    assert body["systemInstruction"]["parts"][0]["text"] == SYSTEM_POLICY
    assert body["contents"] == [{"role": "user", "parts": [{"text": '{"protocol_version":"1.0"}'}]}]
    config_ = body["generationConfig"]
    assert config_["responseMimeType"] == "application/json"
    assert config_["responseSchema"]["type"] == "OBJECT"
    assert config_["responseSchema"]["properties"]["viewport_width"]["type"] == "INTEGER"
    assert config_["responseSchema"]["propertyOrdering"][0] == "kind"
    assert config_["maxOutputTokens"] == 256 and config_["candidateCount"] == 1
    assert config_["thinkingConfig"] == {"thinkingBudget": 0}
    assert KEY not in sent.content.decode()  # the key is only a header


async def test_flash_lite_requests_minimal_thinking_and_reserves_output_tokens():
    body = envelope()
    body["usageMetadata"]["thoughtsTokenCount"] = 32
    body["candidates"][0]["content"]["parts"] = [
        {"text": "hidden", "thought": True},
        {"text": '{"kind":"stop","stop_reason":"task_completed"}'},
    ]
    recorder = Recorder(lambda req: httpx.Response(200, json=body))
    provider = GeminiPlanningProvider(
        KEY, "gemini-3.5-flash-lite", transport=httpx.MockTransport(recorder)
    )
    reply = await provider.complete(request())
    sent = json.loads(recorder.requests[0].content)
    assert str(recorder.requests[0].url).endswith("/models/gemini-3.5-flash-lite:generateContent")
    assert sent["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "MINIMAL"}
    assert sent["generationConfig"]["maxOutputTokens"] == 256 + THINKING_TOKEN_RESERVE
    assert sent["generationConfig"]["responseMimeType"] == "application/json"
    assert "tools" not in sent
    assert reply.text == '{"kind":"stop","stop_reason":"task_completed"}'
    assert (reply.usage.thoughts_tokens, reply.usage.output_tokens) == (32, 14)
    assert thinking_config("gemini-2.5-flash") == {"thinkingBudget": 0}
    assert thinking_config("gemini-2.5-pro") == {"thinkingBudget": 128}
    assert output_token_cap("gemini-2.5-flash", 256) == 256
    assert output_token_cap("gemini-3.5-flash-lite", 256) == 512


async def test_usage_is_recorded_only_as_reported():
    provider, _ = make_provider(lambda req: httpx.Response(200, json=envelope()))
    usage = (await provider.complete(request())).usage
    assert (usage.input_tokens, usage.output_tokens, usage.total_tokens) == (812, 14, 826)
    provider, _ = make_provider(lambda req: httpx.Response(200, json=envelope(usage=False)))
    missing = (await provider.complete(request())).usage
    assert missing == p.ProviderUsage() and not missing.reported
    bogus = envelope()
    bogus["usageMetadata"] = {"promptTokenCount": "812", "candidatesTokenCount": True, "totalTokenCount": -1}
    provider, _ = make_provider(lambda req: httpx.Response(200, json=bogus))
    assert (await provider.complete(request())).usage == p.ProviderUsage()


async def test_thought_parts_are_never_used_as_reply_text():
    body = envelope()
    body["candidates"][0]["content"]["parts"] = [
        {"text": "secret chain of thought", "thought": True},
        {"text": '{"kind":"action","action":"observe_focus_state"}'},
    ]
    provider, _ = make_provider(lambda req: httpx.Response(200, json=body))
    assert (await provider.complete(request())).text == '{"kind":"action","action":"observe_focus_state"}'


ERRORS = {
    "auth_401": (lambda req: httpx.Response(401, json={"error": {"message": KEY}}), p.PROVIDER_AUTH_FAILED, "fatal"),
    "auth_403": (lambda req: httpx.Response(403), p.PROVIDER_AUTH_FAILED, "fatal"),
    "bad_request": (lambda req: httpx.Response(400), p.PROVIDER_REQUEST_REJECTED, "fatal"),
    "model_missing": (lambda req: httpx.Response(404), p.PROVIDER_MODEL_NOT_FOUND, "fatal"),
    "rate_limited": (lambda req: httpx.Response(429), p.PROVIDER_RATE_LIMITED, "transient"),
    "server_error": (lambda req: httpx.Response(503), p.PROVIDER_SERVER_ERROR, "transient"),
    "teapot": (lambda req: httpx.Response(418), p.PROVIDER_HTTP_ERROR, "fatal"),
    "redirect_not_followed": (lambda req: httpx.Response(302, headers={"location": "https://evil.invalid/"}),
                              p.PROVIDER_HTTP_ERROR, "fatal"),
    "not_json": (lambda req: httpx.Response(200, content=b"<html>oops</html>"), p.PROVIDER_MALFORMED_RESPONSE,
                 "transient"),
    "json_array": (lambda req: httpx.Response(200, json=[1, 2]), p.PROVIDER_MALFORMED_RESPONSE, "transient"),
    "no_candidates": (lambda req: httpx.Response(200, json={"candidates": []}), p.PROVIDER_EMPTY_RESPONSE,
                      "transient"),
    "empty_text": (lambda req: httpx.Response(200, json=envelope(text="  ")), p.PROVIDER_EMPTY_RESPONSE,
                   "transient"),
    "no_parts": (lambda req: httpx.Response(200, json={"candidates": [{"finishReason": "STOP"}]}),
                 p.PROVIDER_EMPTY_RESPONSE, "transient"),
    "parts_not_list": (lambda req: httpx.Response(200, json={"candidates": [{"content": {"parts": "x"}}]}),
                       p.PROVIDER_MALFORMED_RESPONSE, "transient"),
    "blocked_prompt": (lambda req: httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}}),
                       p.PROVIDER_BLOCKED_PROMPT, "fatal"),
    "blocked_output": (lambda req: httpx.Response(200, json=envelope(finish="SAFETY")), p.PROVIDER_BLOCKED_OUTPUT,
                       "fatal"),
    "truncated": (lambda req: httpx.Response(200, json=envelope(text='{"kind":', finish="MAX_TOKENS")),
                  p.PROVIDER_OUTPUT_TRUNCATED, "invalid_output"),
    "tool_call": (lambda req: httpx.Response(200, json={"candidates": [{"content": {"parts": [
        {"functionCall": {"name": "run_shell", "args": {"cmd": "dir"}}}]}}]}),
        p.PROVIDER_TOOL_CALL_REJECTED, "invalid_output"),
    "oversized": (lambda req: httpx.Response(200, content=b"{" + b" " * (MAX_ENVELOPE_BYTES + 10) + b"}"),
                  p.PROVIDER_RESPONSE_TOO_LARGE, "fatal"),
}


def _raise(exc):
    def respond(req):
        raise exc
    return respond


ERRORS.update({
    "timeout": (_raise(httpx.ReadTimeout("slow")), p.PROVIDER_TIMEOUT, "transient"),
    "connect_error": (_raise(httpx.ConnectError("refused")), p.PROVIDER_UNAVAILABLE, "transient"),
    "decoding_error": (_raise(httpx.DecodingError("bad gzip")), p.PROVIDER_HTTP_ERROR, "fatal"),
})


@pytest.mark.parametrize("name", sorted(ERRORS))
async def test_every_abnormal_response_maps_to_a_stable_sanitized_code(name):
    respond, code, kind = ERRORS[name]
    provider, recorder = make_provider(respond)
    with pytest.raises(p.ProviderError) as info:
        await provider.complete(request())
    assert info.value.reason_code == code and info.value.kind.value == kind
    assert str(info.value) == code and KEY not in repr(info.value)
    assert len(recorder.requests) <= 1  # the adapter itself never retries


async def test_cancellation_during_a_provider_request_propagates():
    entered, release = asyncio.Event(), asyncio.Event()

    async def hang(req):
        entered.set()
        await release.wait()
        return httpx.Response(200, json=envelope())

    provider = GeminiPlanningProvider(KEY, MODEL, transport=httpx.MockTransport(hang))
    task = asyncio.create_task(provider.complete(request()))
    await asyncio.wait_for(entered.wait(), timeout=5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


@pytest.mark.parametrize("model_id", ["", "Gemini", "../models/x", "gemini/../../x", "gemini?key=1",
                                      "gemini 2.5", "https://evil.invalid", "a" * 65, ".hidden", None, 5])
def test_model_ids_that_could_alter_the_endpoint_are_rejected(model_id):
    assert not is_valid_model_id(model_id)
    with pytest.raises(ValueError):
        GeminiPlanningProvider(KEY, model_id)


def test_provider_repr_and_endpoint_never_include_the_key():
    provider = GeminiPlanningProvider(KEY, MODEL)
    assert KEY not in repr(provider) and KEY not in provider.endpoint
    assert provider.uses_default_transport is True
    assert GeminiPlanningProvider(KEY, MODEL, transport=httpx.MockTransport(lambda r: None)).uses_default_transport \
        is False
    with pytest.raises(ValueError):
        GeminiPlanningProvider("  ", MODEL)


def test_gemini_schema_conversion_keeps_the_vocabulary():
    converted = to_gemini_schema(response_json_schema())
    assert converted["type"] == "OBJECT" and converted["required"] == ["kind"]
    assert converted["properties"]["action"]["enum"] == response_json_schema()["properties"]["action"]["enum"]


# --- configuration / readiness ------------------------------------------------------------------------


@pytest.mark.parametrize("env, status, reason", [
    ({}, "not_configured", "MISSING_API_KEY"),
    ({"GEMINI_API_KEY": "   "}, "not_configured", "MISSING_API_KEY"),
    ({"GEMINI_API_KEY": KEY, "AGENT_AI_DISABLED": "1"}, "disabled", "AGENT_AI_DISABLED"),
    ({"GEMINI_API_KEY": KEY, "AGENT_GEMINI_MODEL": "../x"}, "misconfigured", "MODEL_ID_INVALID"),
    ({"GEMINI_API_KEY": KEY, "GEMINI_MODEL": "https://evil.invalid/x"}, "misconfigured", "MODEL_ID_INVALID"),
    ({"GEMINI_API_KEY": KEY}, "ready", "READY"),
])
def test_readiness_reflects_configuration_without_exposing_the_key(env, status, reason):
    settings = config.load_agent_settings(env)
    assert (settings.status, settings.reason_code) == (status, reason)
    view = json.dumps(settings.public_view())
    assert KEY not in view and KEY not in repr(settings) and KEY not in str(settings)
    if status != "ready":
        assert settings.public_view()["instructions"] and settings.model_id is None
        with pytest.raises(RuntimeError):
            settings.create_provider()


def test_model_override_precedence_and_default():
    assert config.load_agent_settings({"GEMINI_API_KEY": KEY}).model_id == config.DEFAULT_MODEL
    assert config.load_agent_settings({"GEMINI_API_KEY": KEY, "GEMINI_MODEL": "gemini-x"}).model_id == "gemini-x"
    both = {"GEMINI_API_KEY": KEY, "GEMINI_MODEL": "gemini-x", "AGENT_GEMINI_MODEL": "gemini-y"}
    assert config.load_agent_settings(both).model_id == "gemini-y"
    provider = config.load_agent_settings(both).create_provider()
    assert provider.model_id == "gemini-y" and provider.uses_default_transport


def test_test_suite_runs_without_a_configured_key(monkeypatch):
    """Suite readiness must not depend on shell AGENT_AI_DISABLED / model vars."""
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("AGENT_AI_DISABLED", "")
    monkeypatch.setenv("GEMINI_MODEL", "")
    monkeypatch.setenv("AGENT_GEMINI_MODEL", "")
    assert config.load_agent_settings().status == "not_configured"
    monkeypatch.setenv("AGENT_AI_DISABLED", "1")
    assert config.load_agent_settings({"GEMINI_API_KEY": ""}).status == "not_configured"
    assert config.load_agent_settings().status == "disabled"
