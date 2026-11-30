"""Automated tests for Synth A11y Checkpoint 3 (accessibility engine).

Deterministic tests never require a live Gemini key or third-party websites.
Fixture scans use Playwright Chromium against offline HTML only.
"""
import json
import os
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

# conftest.py already forced GEMINI_API_KEY="" before imports so load_dotenv
# cannot inject a real developer key (override=False).
from app.ai_summary import summarize
from app.engines.axe_runner import AXE_VERSION, load_axe_source, read_vendored_version
from app.engines.wcag import map_axe_tags_to_wcag
from app.main import app
from app.scanner import DEMO_ACCESSIBLE, DEMO_URL, validate_public_url
from app.scanner.evidence import safe_evidence_path
from app.scanner.fixtures import load_expected_outcomes

client = TestClient(app)


@pytest.fixture(autouse=True)
def _isolate_test_runtime(tmp_path, monkeypatch):
    """Give every test its own DB + evidence dir and block real Gemini credentials."""
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "scans.sqlite3"))
    monkeypatch.setenv("EVIDENCE_DIR", str(tmp_path / "evidence"))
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
    assert payload["version"] == "1.0.0"
    assert DEMO_URL in payload["fixtures"]
    assert DEMO_ACCESSIBLE in payload["fixtures"]


def test_home_served():
    response = client.get("/")
    assert response.status_code == 200
    assert "Synth A11y" in response.text
    assert 'id="scan-form"' in response.text
    assert "demo://accessible" in response.text


def test_static_assets_served():
    css = client.get("/static/styles.css")
    js = client.get("/static/app.js")
    assert css.status_code == 200
    assert "color-scheme" in css.text
    assert js.status_code == 200
    assert "jsonFetch" in js.text
    assert "textContent" in js.text
    assert "innerHTML" not in js.text
    assert "eval(" not in js.text
    assert "document.write" not in js.text


def test_personas_endpoint():
    response = client.get("/api/personas")
    assert response.status_code == 200
    personas = response.json()
    assert {p["id"] for p in personas} == {"keyboard", "screen_reader", "low_vision"}
    # Additive Checkpoint 4 fields must not break legacy consumers.
    assert all("needs" in p and "method" in p and "name" in p for p in personas)
    assert all("capabilities" in p and "provenance" in p for p in personas)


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


def test_demo_scan_legacy_baseline():
    """Checkpoint 2 regression: legacy-only counts stay at the historical 7/3/3/1."""
    response = client.post("/api/scans", json={"url": DEMO_URL, "task_target": "Contact us"})
    assert response.status_code == 200, response.text
    result = response.json()
    legacy_ids = {x["id"] for x in result["issues"] if x.get("source") == "legacy"}
    assert "html-lang" in legacy_ids
    assert "image-alt" in legacy_ids
    assert "form-label" in legacy_ids
    assert "heading-order" in legacy_ids
    assert "custom-control" in legacy_ids
    assert "horizontal-overflow" in legacy_ids
    assert result["summary"]["legacy_issue_count"] == 7
    assert result["summary"]["legacy_serious"] == 3
    assert result["summary"]["legacy_moderate"] == 3
    assert result["summary"]["legacy_minor"] == 1
    # Combined total grows because axe + 320px reflow are additive, not replacements.
    assert result["summary"]["total_issues"] >= 7
    assert result["summary"]["axe_violations"] >= 1
    assert result["keyboard"]["task_status"] == "reachable"
    assert result["keyboard"]["observed_focus_stops"] == 5
    assert result["reflow"]["horizontal_overflow"] is True
    assert result["ai_status"] == "not_requested"
    assert result["ai_summary"] is None
    assert result["schema_version"] == "2.0"
    assert result["app_version"] == "1.0.0"
    assert client.get("/api/scans/" + result["id"]).status_code == 200
    assert any(x["id"] == result["id"] for x in client.get("/api/scans").json())


def test_demo_scan():
    """Preserve the original demo entry-point while documenting combined counts."""
    response = client.post("/api/scans", json={"url": DEMO_URL, "task_target": "Contact us"})
    assert response.status_code == 200, response.text
    result = response.json()
    kinds = {x["id"] for x in result["issues"] if x.get("source") in {"legacy", "reflow", None}}
    assert "html-lang" in kinds
    assert "image-alt" in kinds
    assert "form-label" in kinds
    assert "heading-order" in kinds
    assert "custom-control" in kinds
    assert "horizontal-overflow" in kinds
    assert result["keyboard"]["task_status"] == "reachable"
    assert result["keyboard"]["observed_focus_stops"] == 5
    assert result["summary"]["legacy_issue_count"] == 7
    assert result["summary"]["legacy_serious"] == 3
    assert result["summary"]["legacy_moderate"] == 3
    assert result["summary"]["legacy_minor"] == 1
    assert result["reflow"]["horizontal_overflow"] is True
    assert result["ai_status"] == "not_requested"
    assert result["ai_summary"] is None


def test_unobserved_keyboard_target():
    response = client.post(
        "/api/scans",
        json={"url": DEMO_URL, "task_target": "NoSuchControlXYZ", "use_ai": False},
    )
    assert response.status_code == 200
    keyboard = response.json()["keyboard"]
    assert keyboard["task_status"] == "not_observed"
    assert "Manual testing" in keyboard["task_message"] or "not_observed" in keyboard["task_message"]


def test_scan_persists_json_document():
    created = client.post("/api/scans", json={"url": DEMO_URL, "task_target": "Contact us"}).json()
    fetched = client.get(f"/api/scans/{created['id']}").json()
    assert fetched["id"] == created["id"]
    assert fetched["summary"] == created["summary"]
    assert fetched["issues"] == created["issues"]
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
    assert result["summary"]["legacy_issue_count"] == 7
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


def test_axe_vendor_loads():
    source = load_axe_source()
    assert "axe" in source.lower()
    assert read_vendored_version() == AXE_VERSION == "4.14.1"


def test_wcag_mapping_known_tags():
    mapped = map_axe_tags_to_wcag(["wcag2a", "wcag21aa", "wcag111", "best-practice", "cat.color"])
    assert "1.1.1" in mapped["criteria"]
    assert "A" in mapped["levels"]
    assert "AA" in mapped["levels"]
    assert mapped["is_best_practice"] is True
    assert mapped["is_wcag_related"] is True
    # Do not invent criteria from unknown tags.
    junk = map_axe_tags_to_wcag(["not-a-real-wcag-tag"])
    assert junk["criteria"] == []
    assert junk["is_wcag_related"] is False


def test_inaccessible_fixture_matches_expectations():
    expected = load_expected_outcomes()["fixtures"][DEMO_URL]
    result = client.post(
        "/api/scans",
        json={"url": DEMO_URL, "task_target": expected["keyboard"]["task_target"]},
    ).json()
    assert expected["page_title_contains"] in result["page_title"]
    legacy_ids = {i["id"] for i in result["issues"] if i.get("source") == "legacy"}
    assert set(expected["legacy"]["required_issue_ids"]).issubset(legacy_ids)
    assert result["summary"]["legacy_issue_count"] == expected["legacy"]["issue_count"]
    assert result["keyboard"]["task_status"] == expected["keyboard"]["task_status"]
    assert result["keyboard"]["observed_focus_stops"] >= expected["keyboard"]["observed_focus_stops_min"]
    assert result["keyboard"]["activation"]["status"] == expected["keyboard"]["activation"]["expect"]
    assert result["reflow"]["horizontal_overflow"] is expected["reflow"]["overflow_640"]
    assert result["reflow"]["wcag_reflow_320"]["horizontal_overflow"] is expected["reflow"]["overflow_320"]
    axe_rules = {i.get("rule_id") for i in result["issues"] if i.get("source") == "axe"}
    assert axe_rules.intersection(expected["axe"]["expect_rule_ids_any"])
    assert result["summary"]["axe_violations"] >= expected["axe"]["expect_violations_min"]
    assert result["engines"]["axe"]["status"] == "ok"
    assert result["semantics"]["aria_snapshot_status"] == "ok"
    assert any(e["status"] == "captured" for e in result["evidence"])


def test_accessible_fixture_matches_expectations():
    expected = load_expected_outcomes()["fixtures"][DEMO_ACCESSIBLE]
    result = client.post(
        "/api/scans",
        json={"url": DEMO_ACCESSIBLE, "task_target": expected["keyboard"]["task_target"]},
    ).json()
    assert expected["page_title_contains"] in result["page_title"]
    legacy_ids = {i["id"] for i in result["issues"] if i.get("source") == "legacy"}
    assert legacy_ids.isdisjoint(set(expected["legacy"]["forbidden_issue_ids"]))
    assert result["keyboard"]["task_status"] == expected["keyboard"]["task_status"]
    assert result["keyboard"]["observed_focus_stops"] >= expected["keyboard"]["observed_focus_stops_min"]
    assert result["keyboard"]["activation"]["status"] == expected["keyboard"]["activation"]["expect"]
    assert result["reflow"]["horizontal_overflow"] is expected["reflow"]["overflow_640"]
    assert result["reflow"]["wcag_reflow_320"]["horizontal_overflow"] is expected["reflow"]["overflow_320"]
    assert result["summary"]["axe_violations"] == 0
    assert result["engines"]["axe"]["status"] == "ok"
    # Selected rules should not appear as violations on the accessible fixture.
    axe_rules = {i.get("rule_id") for i in result["issues"] if i.get("source") == "axe"}
    assert axe_rules.isdisjoint(set(expected["axe"]["expect_selected_rules_pass"]))


def test_evidence_endpoint_and_path_safety(tmp_path, monkeypatch):
    monkeypatch.setenv("EVIDENCE_DIR", str(tmp_path / "evidence"))
    result = client.post("/api/scans", json={"url": DEMO_URL, "task_target": "Contact us"}).json()
    captured = [e for e in result["evidence"] if e["status"] == "captured"]
    assert captured
    evidence_id = captured[0]["id"]
    ok = client.get(f"/api/scans/{result['id']}/evidence/{evidence_id}")
    assert ok.status_code == 200
    assert ok.headers["content-type"].startswith("image/png")
    missing = client.get(f"/api/scans/{result['id']}/evidence/not-real")
    assert missing.status_code == 404
    with pytest.raises(ValueError):
        safe_evidence_path(result["id"], "../etc/passwd")
    with pytest.raises(ValueError):
        safe_evidence_path("../../../tmp", "overview")


def test_legacy_report_compatibility_render_fields():
    """Old reports without schema_version still expose issues/keyboard/summary."""
    legacy_doc = {
        "id": "legacycompat01",
        "created_at": "2026-11-29T00:00:00+00:00",
        "url": DEMO_URL,
        "page_title": "Old report",
        "summary": {"total_issues": 1, "serious": 0, "moderate": 1, "minor": 0},
        "issues": [{
            "id": "html-lang",
            "persona": "screen_reader",
            "impact": "moderate",
            "title": "Document language not specified",
            "selector": "html",
            "help": "Add lang",
        }],
        "keyboard": {
            "observed_focus_stops": 1,
            "focus_path_sample": [{"tag": "a", "label": "Contact us"}],
            "task_target": "Contact us",
            "task_status": "reachable",
            "task_message": "ok",
        },
        "ai_status": "not_requested",
        "ai_summary": None,
    }
    # Persist via database helper to simulate a pre-0.2.0 document.
    from app.database import save_scan, get_scan
    saved = save_scan(legacy_doc)
    fetched = get_scan(saved["id"])
    assert "schema_version" not in fetched or fetched.get("schema_version") is None
    assert fetched["issues"][0]["title"] == "Document language not specified"
    api = client.get(f"/api/scans/{saved['id']}")
    assert api.status_code == 200
    assert api.json()["keyboard"]["task_status"] == "reachable"


def test_axe_engine_failure_is_not_a_pass(monkeypatch):
    async def failing_axe(_page):
        return {
            "meta": {
                "engine": "axe-core",
                "version": AXE_VERSION,
                "status": "error",
                "error": "simulated failure",
                "violation_count": 0,
                "incomplete_count": 0,
                "passes_count": 0,
                "inapplicable_count": 0,
                "supported_wcag_tag_sets": [],
            },
            "violations": [],
            "incomplete": [],
        }

    monkeypatch.setattr("app.scanner.run_axe_audit", failing_axe)
    result = client.post("/api/scans", json={"url": DEMO_URL, "task_target": "Contact us"}).json()
    assert result["engines"]["axe"]["status"] == "error"
    assert result["summary"]["axe_violations"] == 0
    # Legacy findings still present; failure must not be presented as a clean pass.
    assert result["summary"]["legacy_issue_count"] == 7
    assert result["disclaimer"]


def test_dashboard_escapes_untrusted_issue_text():
    js = Path(__file__).resolve().parents[1] / "app" / "static" / "app.js"
    text = js.read_text(encoding="utf-8")
    assert "textContent" in text
    assert "innerHTML" not in text
    assert "eval(" not in text
    assert "document.write" not in text
    # Help URLs are allowlisted to Deque, not arbitrary injection.
    assert "dequeuniversity.com" in text


def test_source_counts_not_conflated():
    result = client.post("/api/scans", json={"url": DEMO_URL, "task_target": "Contact us"}).json()
    assert "source_counts" in result
    assert result["source_counts"]["legacy"] == result["summary"]["legacy_issue_count"]
    assert result["source_counts"]["axe_violations"] == result["summary"]["axe_violations"]
    assert "dedupe_policy" in result["source_counts"]
    assert result["summary"]["counts_represent_unique_violations"] is False
    assert result["summary"]["combined_finding_rows"] == result["summary"]["total_issues"]
    # Overlapping engines: combined rows exceed either single source alone.
    assert result["summary"]["combined_finding_rows"] > result["summary"]["legacy_issue_count"]
    assert result["summary"]["combined_finding_rows"] > result["summary"]["axe_violations"]
    legacy_lang = any(i.get("id") == "html-lang" for i in result["issues"] if i.get("source") == "legacy")
    axe_lang = any(i.get("rule_id") == "html-has-lang" for i in result["issues"] if i.get("source") == "axe")
    assert legacy_lang and axe_lang


def test_evidence_rejects_unsafe_ids():
    bad = client.get("/api/scans/../etc/passwd/evidence/overview")
    assert bad.status_code in {400, 404, 422}
    crafted = client.get("/api/scans/not!safe/evidence/overview")
    assert crafted.status_code == 400


def test_wcag_mapping_four_digit_criterion():
    mapped = map_axe_tags_to_wcag(["wcag1410", "wcag21aa"])
    assert "1.4.10" in mapped["criteria"]
    assert "AA" in mapped["levels"]
    assert "2.1" in mapped["versions"]
    assert mapped["is_wcag_related"] is True


def test_fixture_activation_no_dom_mutation_or_programmatic_focus():
    inaccessible = client.post(
        "/api/scans", json={"url": DEMO_URL, "task_target": "Contact us"}
    ).json()
    accessible = client.post(
        "/api/scans", json={"url": DEMO_ACCESSIBLE, "task_target": "Contact us"}
    ).json()
    for result, expected_status in (
        (inaccessible, "not_keyboard_operable"),
        (accessible, "activated"),
    ):
        activation = result["keyboard"]["activation"]
        assert activation["status"] == expected_status
        assert activation["dom_mutated"] is False
        assert activation["programmatic_focus_on_target"] is False
        assert activation["method"] == "keyboard-tab-then-enter"
        assert result["keyboard"]["probe_status"] == "ok"
        assert result["engines"]["keyboard"]["status"] == "ok"


@pytest.mark.asyncio
async def test_keyboard_probe_failure_never_reports_ok():
    from playwright.async_api import Error as PlaywrightError
    from app.scanner.keyboard import keyboard_probe

    class BoomKeyboard:
        async def press(self, *_args, **_kwargs):
            raise PlaywrightError("simulated keyboard failure")

    class BoomPage:
        keyboard = BoomKeyboard()

        async def evaluate(self, *_args, **_kwargs):
            return None

    result = await keyboard_probe(BoomPage(), "Contact us", url=DEMO_URL)
    assert result["probe_status"] == "error"
    assert result["probe_errors"]
    assert result["task_status"] == "error"
    # Engine summary must not claim ok when the probe failed.
    from app.scanner.report import build_report

    report = build_report(
        url=DEMO_URL,
        run_id="a" * 32,
        legacy={"issues": [], "meta": {"status": "ok"}, "heading_count": 0, "interactive_count": 0},
        axe={"meta": {"status": "ok"}, "violations": [], "incomplete": []},
        keyboard=result,
        reflow={"horizontal_overflow": False, "document_width": 0, "viewport_width": 0},
        reflow_issues=[],
        semantics={"aria_snapshot_status": "ok"},
        evidence=[],
    )
    assert report["engines"]["keyboard"]["status"] == "error"
    assert report["engines"]["keyboard"]["status"] != "ok"


@pytest.mark.asyncio
async def test_screenshot_failure_does_not_store_a_local_path(tmp_path, monkeypatch):
    from app.scanner.evidence import _shot, ensure_run_dir

    monkeypatch.setenv("EVIDENCE_DIR", str(tmp_path / "evidence"))

    class FailingPage:
        async def screenshot(self, **_kwargs):
            raise OSError(r"C:\Users\someone\OneDrive - Capstone\evidence\overview.png")

    run_dir = ensure_run_dir("a" * 32)
    item = await _shot(FailingPage(), run_dir, "overview")
    assert item["status"] == "error"
    assert item["rel_path"] is None
    assert "Users" not in item["reason"]
    assert "OneDrive" not in item["reason"]
    assert "\\" not in item["reason"]
    assert item["reason"] == "Evidence file could not be written"


def test_evidence_rejects_resolved_path_outside_storage(tmp_path, monkeypatch):
    from app.scanner.evidence import _assert_under_storage

    storage = tmp_path / "evidence"
    storage.mkdir()
    monkeypatch.setenv("EVIDENCE_DIR", str(storage))
    outside = tmp_path / "outside" / "overview.png"
    outside.parent.mkdir()
    outside.write_bytes(b"not-inside-storage")
    with pytest.raises(ValueError, match="escapes"):
        _assert_under_storage(outside, storage, ("run1", "overview.png"))
    # Wrong layout under storage (too deep / wrong id) is also rejected.
    nested = storage / "run1" / "nested" / "overview.png"
    nested.parent.mkdir(parents=True)
    nested.write_bytes(b"x")
    with pytest.raises(ValueError, match="escapes"):
        _assert_under_storage(nested, storage, ("run1", "overview.png"))


def test_evidence_rejects_symlink_escape(tmp_path, monkeypatch):
    storage = tmp_path / "evidence"
    storage.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    secret = outside / "overview.png"
    secret.write_bytes(b"not-inside-storage")
    run_id = "symlinkrun01"
    run_link = storage / run_id
    try:
        run_link.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("Filesystem does not allow directory symlinks in this environment")
    monkeypatch.setenv("EVIDENCE_DIR", str(storage))
    with pytest.raises(ValueError, match="escapes"):
        safe_evidence_path(run_id, "overview")

    # File symlink inside a real run dir must also be rejected when it resolves outside.
    real_run = "realrun01"
    (storage / real_run).mkdir()
    file_link = storage / real_run / "overview.png"
    try:
        file_link.symlink_to(secret)
    except OSError:
        pytest.skip("Filesystem does not allow file symlinks in this environment")
    with pytest.raises(ValueError, match="escapes"):
        safe_evidence_path(real_run, "overview")
