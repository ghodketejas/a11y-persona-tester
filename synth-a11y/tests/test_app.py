"""Baseline automated tests for Synth A11y MVP (Checkpoint 2).

Deterministic tests never require a live Gemini key or third-party websites.
The demo scan uses Playwright Chromium against an offline HTML fixture.
"""
import json
import os
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

# conftest.py already forced GEMINI_API_KEY="" before imports so load_dotenv
# cannot inject a real developer key (override=False).
from app.ai_summary import summarize
from app.main import app
from app.scanner import DEMO_URL, validate_public_url

client = TestClient(app)


@pytest.fixture(autouse=True)
def _isolate_test_runtime(tmp_path, monkeypatch):
    """Give every test its own DB file and block real Gemini credentials."""
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "scans.sqlite3"))
    monkeypatch.setenv("GEMINI_API_KEY", "")
    yield


def test_gemini_credentials_isolated():
    """Real developer keys must not be visible to the default test process."""
    assert os.getenv("GEMINI_API_KEY", "") == ""


def test_health():
    response = client.get("/api/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["app"] == "Synth A11y"
    assert payload["version"] == "0.1.0"


def test_home_served():
    response = client.get("/")
    assert response.status_code == 200
    assert "Synth A11y" in response.text
    assert 'id="scan-form"' in response.text


def test_static_assets_served():
    css = client.get("/static/styles.css")
    js = client.get("/static/app.js")
    assert css.status_code == 200
    assert "color-scheme" in css.text
    assert js.status_code == 200
    assert "jsonFetch" in js.text


def test_personas_endpoint():
    response = client.get("/api/personas")
    assert response.status_code == 200
    personas = response.json()
    assert {p["id"] for p in personas} == {"keyboard", "screen_reader", "low_vision"}


@pytest.mark.parametrize("url", [
    "http://localhost:8000",
    "http://127.0.0.1",
    "http://10.0.0.1",
    "http://192.168.1.1",
    "file:///etc/passwd",
    "http://example.com:8888",
    "ftp://example.com",
    "https://user:pass@example.com/",
])
def test_block_nonpublic_url(url):
    with pytest.raises(ValueError):
        validate_public_url(url, resolve_dns=False)


def test_accept_public_http_url_without_dns():
    assert validate_public_url("https://example.com/path", resolve_dns=False).startswith("https://")


def test_invalid_scan_body_rejected():
    response = client.post("/api/scans", json={"url": "x"})
    assert response.status_code == 422


def test_blocked_private_url_via_api():
    response = client.post(
        "/api/scans",
        json={"url": "http://127.0.0.1", "task_target": "", "use_ai": False},
    )
    assert response.status_code == 422
    assert "Private" in response.json()["detail"] or "blocked" in response.json()["detail"].lower()


def test_missing_scan_returns_404():
    response = client.get("/api/scans/does-not-exist")
    assert response.status_code == 404
    assert response.json()["detail"] == "Scan not found"


def test_demo_scan():
    response = client.post("/api/scans", json={"url": DEMO_URL, "task_target": "Contact us"})
    assert response.status_code == 200, response.text
    result = response.json()
    kinds = {x["id"] for x in result["issues"]}
    assert "html-lang" in kinds
    assert "image-alt" in kinds
    assert "form-label" in kinds
    assert "heading-order" in kinds
    assert "custom-control" in kinds
    assert "horizontal-overflow" in kinds
    assert result["keyboard"]["task_status"] == "reachable"
    assert result["keyboard"]["observed_focus_stops"] == 5
    assert result["summary"]["total_issues"] == 7
    assert result["summary"]["serious"] == 3
    assert result["summary"]["moderate"] == 3
    assert result["summary"]["minor"] == 1
    assert result["reflow"]["horizontal_overflow"] is True
    assert result["ai_status"] == "not_requested"
    assert result["ai_summary"] is None
    assert client.get("/api/scans/" + result["id"]).status_code == 200
    assert any(x["id"] == result["id"] for x in client.get("/api/scans").json())


def test_unobserved_keyboard_target():
    response = client.post(
        "/api/scans",
        json={"url": DEMO_URL, "task_target": "NoSuchControlXYZ", "use_ai": False},
    )
    assert response.status_code == 200
    keyboard = response.json()["keyboard"]
    assert keyboard["task_status"] == "not_observed"
    assert "Manual testing" in keyboard["task_message"]


def test_scan_persists_json_document():
    created = client.post("/api/scans", json={"url": DEMO_URL, "task_target": "Contact us"}).json()
    fetched = client.get(f"/api/scans/{created['id']}").json()
    assert fetched["id"] == created["id"]
    assert fetched["summary"] == created["summary"]
    assert fetched["issues"] == created["issues"]
    # Downloadable report content is the same document returned by the API.
    assert json.loads(json.dumps(fetched))["url"] == DEMO_URL


def test_ai_disabled_by_default():
    result = client.post("/api/scans", json={"url": DEMO_URL, "use_ai": False}).json()
    assert result["ai_status"] == "not_requested"
    assert result["ai_summary"] is None


def test_ai_requested_without_key_keeps_scan():
    assert os.getenv("GEMINI_API_KEY", "") == ""
    result = client.post(
        "/api/scans",
        json={"url": DEMO_URL, "task_target": "Contact us", "use_ai": True},
    ).json()
    assert result["ai_status"] == "not_configured"
    assert result["ai_summary"] is None
    assert result["summary"]["total_issues"] == 7
    assert result["id"]


@pytest.mark.asyncio
async def test_ai_summary_success_mock(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-real")

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": "Mock accessibility summary."}]}}]}

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, *args, **kwargs):
            return FakeResponse()

    sample = {"issues": [{"id": "html-lang", "impact": "moderate", "title": "lang missing"}]}
    with patch("app.ai_summary.httpx.AsyncClient", FakeClient):
        text, status = await summarize(sample)
    assert status == "generated"
    assert "Mock accessibility summary." in text


@pytest.mark.asyncio
async def test_ai_summary_http_error_mock(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-real")

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, *args, **kwargs):
            request = httpx.Request("POST", "https://example.invalid")
            response = httpx.Response(401, request=request)
            raise httpx.HTTPStatusError("unauthorized", request=request, response=response)

    with patch("app.ai_summary.httpx.AsyncClient", FakeClient):
        text, status = await summarize({"issues": []})
    assert text is None
    assert status.startswith("unavailable")


@pytest.mark.asyncio
async def test_ai_summary_timeout_mock(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-real")

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, *args, **kwargs):
            raise httpx.TimeoutException("timed out")

    with patch("app.ai_summary.httpx.AsyncClient", FakeClient):
        text, status = await summarize({"issues": []})
    assert text is None
    assert "TimeoutException" in status


@pytest.mark.asyncio
async def test_ai_summary_rate_limit_mock(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-real")

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, *args, **kwargs):
            request = httpx.Request("POST", "https://example.invalid")
            response = httpx.Response(429, request=request)
            raise httpx.HTTPStatusError("rate limited", request=request, response=response)

    with patch("app.ai_summary.httpx.AsyncClient", FakeClient):
        text, status = await summarize({"issues": []})
    assert text is None
    assert status.startswith("unavailable")


@pytest.mark.asyncio
async def test_ai_summary_malformed_response_mock(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-real")

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"candidates": []}

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, *args, **kwargs):
            return FakeResponse()

    with patch("app.ai_summary.httpx.AsyncClient", FakeClient):
        text, status = await summarize({"issues": []})
    assert text is None
    assert "IndexError" in status or "KeyError" in status


@pytest.mark.asyncio
async def test_ai_summary_empty_text_mock(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-real")

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": "   "}]}}]}

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, *args, **kwargs):
            return FakeResponse()

    with patch("app.ai_summary.httpx.AsyncClient", FakeClient):
        text, status = await summarize({"issues": []})
    assert text is None
    assert status == "generated"


def test_browser_failure_message(monkeypatch):
    async def boom(_url, _task_target=""):
        from app.scanner import ScanError
        raise ScanError("Chromium is not installed. Run: python -m playwright install chromium")

    monkeypatch.setattr("app.main.scan_site", boom)
    response = client.post("/api/scans", json={"url": DEMO_URL})
    assert response.status_code == 422
    assert "Chromium" in response.json()["detail"]
