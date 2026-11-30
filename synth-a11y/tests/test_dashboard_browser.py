"""Browser checks for the local dashboard. Offline fixtures and temp data only."""
from __future__ import annotations

import json
import os
import socket
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
import uvicorn
from playwright.sync_api import sync_playwright

from app.database import save_scan
from app.main import app
from app.personas.builtins import get_builtin
from app.personas.library import save_generated_draft
from app.personas.schema import PersonaProfile, Provenance, ReviewStatus

pytestmark = pytest.mark.usefixtures("isolated_runtime")

AXE_SOURCE = (
    Path(__file__).resolve().parents[1] / "app" / "vendor" / "axe-core" / "axe.min.js"
).read_text(encoding="utf-8")
VIEWS = ("overview", "scan", "personas", "tasks", "results", "history")
WIDTHS = (320, 640, 768, 1280)


def _free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


@pytest.fixture
def dashboard_origin(isolated_runtime):
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    origin = f"http://127.0.0.1:{port}"
    deadline = time.time() + 15
    while time.time() < deadline:
        try:
            response = httpx.get(f"{origin}/api/health", timeout=0.5)
            if response.status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.05)
    else:
        server.should_exit = True
        raise RuntimeError("dashboard server did not start")
    yield origin
    server.should_exit = True
    thread.join(timeout=5)


def _evidence_dir() -> Path | None:
    folder = os.environ.get("DASHBOARD_EVIDENCE_DIR")
    if not folder:
        return None
    path = Path(folder)
    path.mkdir(parents=True, exist_ok=True)
    return path


def _shot(page, name: str) -> None:
    folder = _evidence_dir()
    if folder is not None:
        page.screenshot(path=str(folder / name), full_page=True)


def _record(name: str, payload) -> None:
    folder = _evidence_dir()
    if folder is not None:
        (folder / name).write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _axe(page) -> dict:
    page.evaluate(AXE_SOURCE)
    return page.evaluate(
        """() => axe.run(document, {resultTypes: ['violations', 'incomplete']}).then(result => ({
          violations: result.violations.map(item => ({
            id: item.id,
            impact: item.impact,
            nodes: item.nodes.length,
            targets: item.nodes.slice(0, 3).map(node => String(node.target))
          })),
          incomplete: result.incomplete.map(item => ({
            id: item.id,
            impact: item.impact,
            nodes: item.nodes.length,
            target: item.nodes[0] ? String(item.nodes[0].target) : '',
            html: item.nodes[0] ? String(item.nodes[0].html).slice(0, 180) : ''
          }))
        }))"""
    )


def _assert_clean(result: dict, label: str) -> None:
    assert result["violations"] == [], f"{label}: {json.dumps(result['violations'])}"


def _overflow(page) -> dict:
    return page.evaluate(
        """() => {
          const root = document.documentElement;
          const view = root.clientWidth;
          const escaped = [];
          document.querySelectorAll('body *').forEach(node => {
            if (node.classList.contains('visually-hidden')) return;
            const rect = node.getBoundingClientRect();
            if (rect.width === 0 && rect.height === 0) return;
            const sticksOut = rect.right > view + 1 || rect.left < -1;
            if (!sticksOut) return;
            let parent = node.parentElement;
            let contained = false;
            while (parent) {
              const overflow = getComputedStyle(parent).overflowX;
              if (overflow === 'auto' || overflow === 'scroll') {
                const box = parent.getBoundingClientRect();
                contained = box.left >= -1 && box.right <= view + 1;
                break;
              }
              parent = parent.parentElement;
            }
            if (!contained) {
              escaped.push({
                tag: node.tagName,
                id: node.id || '',
                className: String(node.className).slice(0, 60),
                left: Math.round(rect.left),
                right: Math.round(rect.right)
              });
            }
          });
          return {
            overflowX: getComputedStyle(root).overflowX,
            scrollWidth: root.scrollWidth,
            clientWidth: view,
            escaped: escaped.slice(0, 8)
          };
        }"""
    )


def _assert_no_page_overflow(page, label: str) -> None:
    box = _overflow(page)
    assert box["overflowX"] == "visible", f"{label}: page overflow is {box['overflowX']}"
    assert box["scrollWidth"] <= box["clientWidth"] + 1, f"{label}: {box}"
    assert box["escaped"] == [], f"{label}: content outside the viewport is not in a scroll region: {box['escaped']}"


def _active_id(page) -> str:
    return page.evaluate("() => (document.activeElement && document.activeElement.id) || ''")


def _press_until(page, predicate: str, key: str = "Tab", limit: int = 40) -> None:
    for _ in range(limit):
        if page.evaluate(predicate):
            return
        page.keyboard.press(key)
    raise AssertionError(f"did not reach {predicate}")


def _open(page, origin: str, view: str = "overview"):
    page.goto(f"{origin}#{view}")
    page.wait_for_selector(f"#{view}-heading", state="visible")


@pytest.fixture
def browser_page(dashboard_origin):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        page.set_default_timeout(90_000)
        yield page, dashboard_origin
        browser.close()


def test_keyboard_navigation_axe_and_reflow(browser_page):
    page, origin = browser_page
    _open(page, origin)
    page.keyboard.press("Tab")
    assert "skip-link" in page.evaluate("() => document.activeElement.className")
    page.keyboard.press("Enter")
    assert _active_id(page) == "main"

    _press_until(
        page,
        "() => document.activeElement && document.activeElement.getAttribute('data-nav') === 'scan'",
        key="Shift+Tab",
    )
    page.keyboard.press("Enter")
    assert _active_id(page) == "scan-heading"
    assert page.evaluate("() => location.hash") == "#scan"
    assert page.locator("#scan-form").is_visible()

    measurements = {}
    axe_results = {}
    for width in WIDTHS:
        page.set_viewport_size({"width": width, "height": 800})
        _open(page, origin, "scan")
        page.fill("#site-url", "https://example.com/" + ("very-long-segment-" * 12))
        _assert_no_page_overflow(page, f"scan {width}")
        measurements[str(width)] = _overflow(page)
        _shot(page, f"scan-{width}.png")
    page.set_viewport_size({"width": 1280, "height": 800})

    for view in VIEWS:
        _open(page, origin, view)
        if view == "personas":
            page.locator("#custom-persona-details").locator("summary").click()
            page.locator("#generate-persona-details").locator("summary").click()
        if view == "results":
            page.locator("#show-comparison").click()
            page.locator("#show-task-result").click()
            page.locator("#show-scan-result").click()
        axe_results[view] = _axe(page)
        _assert_clean(axe_results[view], view)
        _assert_no_page_overflow(page, view)
        _shot(page, f"view-{view}.png")

    # Preserve the measured incomplete rule ids for the audit note via an assertion
    # that they were collected, including an empty list.
    assert set(axe_results) == set(VIEWS)
    assert all("incomplete" in item for item in axe_results.values())
    assert measurements["320"]["clientWidth"] == 320
    _record("axe_empty_views.json", axe_results)
    _record("viewport_measurements.json", measurements)


def test_custom_persona_and_mocked_draft_review(browser_page, monkeypatch):
    page, origin = browser_page

    async def fake_generate(request):
        if "fail-closed" in request.requirements:
            return None, "not_configured", "No API key is configured."
        base = get_builtin(request.base_profile_id.value)
        stamp = datetime.now(timezone.utc).isoformat()
        profile = PersonaProfile(
            id=f"draft{uuid4().hex[:12]}",
            display_name=(request.display_name_hint or "Draft for review")[:120],
            base_profile_id=request.base_profile_id,
            provenance=Provenance.AI_GENERATED,
            review_status=ReviewStatus.DRAFT,
            needs=request.requirements[:500],
            method=base.method,
            limitations=base.limitations,
            capabilities=base.capabilities,
            created_at=stamp,
            updated_at=stamp,
        )
        save_generated_draft(profile)
        return profile, "generated", "ok"

    monkeypatch.setattr("app.main.generate_persona_draft", fake_generate)
    _open(page, origin, "personas")
    page.locator("#custom-persona-details").locator("summary").click()
    page.locator("#custom-base").focus()
    assert _active_id(page) == "custom-base"
    page.keyboard.press("Tab")
    assert _active_id(page) == "custom-name"
    page.keyboard.type("Narrow keyboard")
    page.wait_for_selector("input[name='remove-action'][value='text_entry']")
    page.locator("input[name='remove-action'][value='text_entry']").focus()
    page.keyboard.press("Space")
    page.locator("#custom-persona-form button[type='submit']").focus()
    page.keyboard.press("Enter")
    page.wait_for_function("() => document.getElementById('custom-persona-status').textContent.includes('saved')")
    library = httpx.get(f"{origin}/api/personas/library", timeout=10).json()
    custom = next(item for item in library if item["display_name"] == "Narrow keyboard")
    assert "text_entry" not in custom["capabilities"]["allowed_actions"]
    assert custom["review_status"] == "active"

    page.locator("#generate-persona-details").locator("summary").click()
    page.fill("#gen-requirements", "Prefer Tab only")
    page.locator("#generate-draft-btn").click()
    page.wait_for_selector("#accept-draft-btn")
    assert "not active" in page.locator("#persona-draft-review").inner_text().lower()
    page.locator('[data-nav="tasks"]').click()
    task_options = page.locator("#task-persona").evaluate("node => node.textContent")
    assert "Draft for review" not in task_options
    page.locator('[data-nav="personas"]').click()
    page.locator("#accept-draft-btn").click()
    page.wait_for_function("() => document.getElementById('persona-gen-status').textContent.includes('accepted')")
    page.locator('[data-nav="tasks"]').click()
    page.wait_for_function(
        "() => document.getElementById('task-persona').textContent.includes('Draft for review')"
    )

    page.locator('[data-nav="personas"]').click()
    page.fill("#gen-requirements", "fail-closed please")
    page.locator("#generate-draft-btn").click()
    page.wait_for_function("() => document.getElementById('persona-gen-status').textContent.includes('error')")
    assert page.locator("#accept-draft-btn").count() == 0
    _shot(page, "persona-draft-error.png")


def _seed(title: str, issue_title: str = "Plain finding") -> None:
    save_scan({
        "url": "demo://accessible",
        "page_title": title,
        "schema_version": "2.0",
        "app_version": "0.7.0",
        "issues": [{
            "title": issue_title,
            "impact": "serious",
            "help": "help <img src=x>",
            "selector": "<script>nope()</script>",
            "source": "legacy",
            "result_kind": "finding",
        }],
        "summary": {
            "combined_finding_rows": 1,
            "total_issues": 1,
            "legacy_issue_count": 1,
            "axe_violations": 0,
            "axe_incomplete": 0,
            "serious": 1,
            "moderate": 0,
            "minor": 0,
            "counts_represent_unique_violations": False,
        },
        "evidence": [{"id": "../etc/passwd", "status": "captured", "bytes": 10}],
        "ai_status": "not_requested",
    })


def test_scan_race_malicious_text_and_populated_axe(browser_page):
    page, origin = browser_page
    _seed("SEEDED TITLE", "<script>bad()</script>")
    posts = {"n": 0}

    def count(request):
        if request.method == "POST" and request.url.endswith("/api/scans"):
            posts["n"] += 1

    page.on("request", count)
    _open(page, origin, "history")
    page.wait_for_selector("#history .history-row")
    page.locator('[data-nav="scan"]').click()
    page.locator("#use-inaccessible").focus()
    page.keyboard.press("Enter")
    assert page.locator("#site-url").input_value() == "demo://inaccessible"
    page.locator("#submit-btn").focus()
    page.keyboard.press("Enter")
    page.wait_for_function("() => document.getElementById('scan-status').textContent.includes('running')")
    page.locator("#submit-btn").click(force=True)
    page.locator('[data-nav="history"]').click()
    page.locator("#history .history-row").first.click()
    page.wait_for_function(
        "() => document.getElementById('scan-result').innerText.includes('SEEDED TITLE')",
        timeout=90_000,
    )
    page.wait_for_function(
        "() => !document.getElementById('submit-btn').disabled",
        timeout=90_000,
    )
    assert posts["n"] == 1
    result_text = page.locator("#scan-result").inner_text()
    assert "SEEDED TITLE" in result_text
    assert "<script>bad()</script>" in result_text
    assert page.locator("img[src='x']").count() == 0
    assert page.locator("script:not([src])").count() == 0
    assert page.locator("img[src*='passwd']").count() == 0
    assert "Evidence id failed validation" in result_text
    populated = _axe(page)
    _assert_clean(populated, "populated scan")
    _record("axe_populated_scan.json", populated)
    _shot(page, "scan-results-desktop.png")
    page.set_viewport_size({"width": 320, "height": 700})
    _assert_no_page_overflow(page, "populated 320")
    _shot(page, "scan-results-320.png")


def test_task_report_history_and_snapshot_export(browser_page, monkeypatch):
    page, origin = browser_page
    calls = {"n": 0}

    def boom(*_args, **_kwargs):
        calls["n"] += 1
        raise AssertionError("reporting must not construct a provider")

    monkeypatch.setattr("app.agent.config.AgentSettings.create_provider", boom)
    _open(page, origin, "tasks")
    page.wait_for_selector("#task-persona option[value='keyboard']", state="attached")
    page.locator("#task-persona").focus()
    assert _active_id(page) == "task-persona"
    page.keyboard.press("ArrowDown")
    assert page.locator("#task-persona").input_value() == "keyboard"
    page.wait_for_selector("#task-select option[value='nav-contact-accessible']", state="attached")
    page.locator("#task-select").focus()
    page.keyboard.type("Navigate to Contact (accessible")
    assert page.locator("#task-select").input_value() == "nav-contact-accessible"
    page.locator("#planner-deterministic").focus()
    assert page.locator("#planner-deterministic").is_checked()
    page.locator("#task-run-btn").focus()
    page.keyboard.press("Enter")
    page.wait_for_function(
        "() => document.getElementById('task-status').textContent.includes('completed')",
        timeout=90_000,
    )
    result_text = page.locator("#task-result").inner_text()
    assert "success" in result_text
    assert "Independently verified success" in result_text
    assert "Deterministic" in result_text
    page.locator("#show-comparison").click()
    page.locator("#report-refresh-sources").click()
    page.wait_for_selector("#report-run-options input")
    page.locator("#report-run-options input").first.check()
    page.locator("#report-generate-btn").click()
    page.wait_for_selector("#displayed-report-id")
    report_id = page.locator("#displayed-report-id").inner_text().strip()
    assert report_id
    with page.expect_download() as download_info:
        page.locator("#report-export-json").click()
    payload = json.loads(Path(download_info.value.path()).read_text(encoding="utf-8"))
    folder = _evidence_dir()
    if folder is not None:
        (folder / "sample-report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    saved = httpx.get(f"{origin}/api/reports/{report_id}/export", params={"format": "json"}, timeout=30)
    assert saved.status_code == 200
    assert payload["report_id"] == report_id == saved.json()["report_id"]
    assert payload["selection"]["loaded_task_run_ids"] == saved.json()["selection"]["loaded_task_run_ids"]
    page.locator("#report-run-options input").first.uncheck()
    assert page.locator("#report-export-json").is_disabled()
    assert "Selection changed" in page.locator("#report-export-json").inner_text()

    page.reload()
    page.locator('[data-nav="history"]').click()
    page.wait_for_selector("#report-history .history-row")
    page.locator("#report-history .history-row").first.click()
    page.wait_for_function(
        "() => document.getElementById('displayed-report-id')?.textContent.trim() === "
        + json.dumps(report_id)
    )
    assert page.locator("#report-export-json").is_enabled()
    assert calls["n"] == 0
    task_axe = _axe(page)
    _assert_clean(task_axe, "comparison")
    incomplete_ids = {item["id"] for item in task_axe["incomplete"]}
    assert incomplete_ids <= {"color-contrast"}
    scroll = page.locator(".table-scroll").first
    assert scroll.get_attribute("role") == "group"
    _shot(page, "comparison-desktop.png")
    page.set_viewport_size({"width": 320, "height": 700})
    _assert_no_page_overflow(page, "comparison 320")
    _shot(page, "comparison-320.png")


def test_back_button_restores_overview_and_errors_are_not_empty(browser_page):
    """Close-out: browser Back must leave the scan view, and a failed load is not 'none stored'."""
    page, origin = browser_page

    def fail_get(route):
        if route.request.method == "GET" and (
            route.request.url.rstrip("/").endswith("/api/tasks")
            or "/api/scans" in route.request.url
        ):
            route.fulfill(status=500, content_type="application/json", body='{"detail":"down"}')
        else:
            route.continue_()

    page.route("**/*", fail_get)
    page.goto(origin)
    page.wait_for_selector("#overview-heading", state="visible")
    assert page.locator("[role=status]").count() == 0
    assert page.locator("#app-announcer").get_attribute("aria-live") == "polite"
    page.locator('[data-nav="scan"]').click()
    page.wait_for_function("() => location.hash === '#scan'")
    assert page.locator("#view-scan").is_visible()
    page.go_back()
    page.wait_for_function("() => location.hash === ''")
    assert page.locator("#view-overview").is_visible()
    assert page.locator("#view-scan").is_hidden()
    assert _active_id(page) == "overview-heading"

    page.locator('[data-nav="scan"]').click()
    page.locator(".skip-link").focus()
    page.keyboard.press("Enter")
    assert _active_id(page) == "main"
    assert page.locator("#view-scan").is_visible()

    page.goto(f"{origin}#tasks")
    try:
        page.wait_for_function(
            "() => document.getElementById('task-select').textContent.includes('Catalog unavailable')",
            timeout=5000,
        )
    except Exception as exc:
        raise AssertionError(page.locator("#task-select").inner_text()) from exc
    page.locator('[data-nav="history"]').click()
    page.wait_for_function(
        "() => document.getElementById('history').innerText.includes('Scan history is unavailable')"
    )
    assert "No scans are stored" not in page.locator("#history").inner_text()


def test_export_keeps_the_original_report_and_does_not_repeat(browser_page):
    """The download stays tied to the report that was on screen when export started."""
    page, origin = browser_page
    first = httpx.post(f"{origin}/api/reports", json={"persist": True}, timeout=30)
    second = httpx.post(f"{origin}/api/reports", json={"persist": True}, timeout=30)
    assert first.status_code == 200 and second.status_code == 200
    report_a = first.json()["report_id"]
    report_b = second.json()["report_id"]
    page.goto(f"{origin}#history")
    page.locator("#report-history .history-row", has_text=report_a).click()
    page.wait_for_function(
        "id => document.getElementById('displayed-report-id')?.textContent.trim() === id",
        arg=report_a,
    )

    held = {}

    def hold_export(route):
        if route.request.method == "GET" and "/export" in route.request.url:
            held.setdefault("urls", []).append(route.request.url)
            if "route" not in held:
                held["route"] = route
                return
            route.abort()
            return
        route.continue_()

    page.route("**/api/reports/**", hold_export)
    page.locator("#report-export-json").click()
    page.wait_for_function("() => document.getElementById('report-export-json').disabled")
    assert page.locator("#report-export-json").get_attribute("aria-busy") == "true"
    page.locator("#report-export-json").click(force=True)
    page.locator("#report-export-html").click(force=True)
    assert held["urls"] == [url for url in held["urls"] if report_a in url]
    assert len(held["urls"]) == 1

    page.locator('[data-nav="history"]').click()
    page.locator("#report-history .history-row", has_text=report_b).click()
    page.wait_for_function(
        "id => document.getElementById('displayed-report-id')?.textContent.trim() === id",
        arg=report_b,
    )
    held["route"].continue_()
    page.wait_for_function(
        "id => document.getElementById('report-status').textContent.includes(id)",
        arg=report_a,
    )
    assert report_b not in page.locator("#report-status").inner_text()
    assert page.locator("#report-export-json").get_attribute("aria-busy") is None

    def fail_export(route):
        if route.request.method == "GET" and "/export" in route.request.url:
            route.abort()
            return
        route.continue_()

    page.unroute("**/api/reports/**")
    page.route("**/api/reports/**", fail_export)
    page.locator("#report-export-json").click()
    page.wait_for_function(
        "() => document.getElementById('report-status').textContent.includes('Whether the server received it is unknown')"
    )
    assert page.locator("#report-export-json").is_enabled()

    page.unroute("**/api/reports/**")
    page.evaluate(
        """() => {
          window.fetch = async () => ({
            ok: true,
            status: 200,
            headers: {get: () => ''},
            blob: async () => { throw new Error('body-unread'); }
          });
        }"""
    )
    page.locator("#report-export-json").click()
    page.wait_for_function(
        "() => document.getElementById('report-status').textContent.includes('could not read the downloaded file')"
    )
    assert page.locator("#report-export-json").is_enabled()
