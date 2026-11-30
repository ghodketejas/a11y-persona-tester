"""Checkpoint 5: end-to-end deterministic task runs, storage and the task API.

Expected statuses below are written out by hand from the fixture *design*
(accessible page -> success, click-only page -> barrier, absent fact ->
not_observed). They are deliberately not read from the code under test.
"""
import asyncio
import json

import pytest
from fastapi.testclient import TestClient
from playwright.async_api import Error as PlaywrightError

from app import database, main
from app.main import app
from app.personas.library import create_custom_persona, discard_persona, get_persona
from app.personas.schema import ActionType, BaseProfileId, CustomPersonaRequest, Provenance, ReviewStatus
from app.tasks import runner, storage
from app.tasks.api_views import evidence_file_for_run
from app.tasks.catalog import WEEKEND_HOURS, get_task, list_tasks
from app.tasks.fixtures import FIXTURE_SITES, FixturePage, FixtureSite
from app.tasks.models import PersonaSnapshot, TaskLimits, TaskRunRecord, TerminalStatus
from app.tasks.runner import TaskRunRefused, execute_task, run_task

pytestmark = pytest.mark.usefixtures("isolated_runtime")

client = TestClient(app)
PERSONAS = ("keyboard", "screen_reader", "low_vision")
STAMP = "2026-01-01T00:00:00+00:00"
EXPECTED = {
    "nav-contact-accessible": "success",
    "nav-contact-inaccessible": "accessibility_barrier",
    "form-request-accessible": "success",
    "form-request-inaccessible": "accessibility_barrier",
    "info-hours-accessible": "success",
    "info-hours-inaccessible": "accessibility_barrier",
    "info-hours-missing-information": "not_observed",
}


def custom(base, remove, name="Narrowed"):
    return create_custom_persona(CustomPersonaRequest(
        base_profile_id=base, display_name=name, remove_actions=remove))


# --- the matrix ------------------------------------------------------------------------------------


def test_expected_table_covers_every_catalog_task():
    assert set(EXPECTED) == {t.task_id for t in list_tasks()}


@pytest.mark.parametrize("persona_id", PERSONAS)
@pytest.mark.parametrize("task_id", sorted(EXPECTED))
async def test_task_persona_matrix(task_id, persona_id):
    record = await run_task(task_id, persona_id, persist=storage.save_task_run)
    outcome = record.outcome
    assert outcome.status.value == EXPECTED[task_id], (task_id, persona_id, outcome.reason_code)
    assert record.mode == "offline_fixture" and record.app_version == "1.0.0"
    trace = record.trace
    assert [e.sequence for e in trace] == list(range(1, len(trace) + 1))
    assert record.counts.total_steps == len(trace) > 0
    for event in trace:  # a clean run has only dual-approved, executed actions
        assert event.outcome.value == "executed"
        assert event.persona_decision.allowed and event.scope_decision.allowed
        assert event.network_denials == 0
    assert record.counts.denied_attempts == 0 and record.counts.network_denials == 0
    assert storage.load_task_run(record.run_id).outcome.status == outcome.status
    if outcome.status == TerminalStatus.ACCESSIBILITY_BARRIER:
        assert outcome.barrier.probe_confirmed and outcome.barrier.evidence_sequences
        assert set(outcome.barrier.evidence_sequences) <= {e.sequence for e in trace}
    if outcome.status == TerminalStatus.SUCCESS:
        assert outcome.barrier is None and outcome.conditions and all(c.satisfied for c in outcome.conditions)


async def test_actions_are_genuine_and_verified_independently():
    record = await run_task("form-request-accessible", "keyboard")
    obs = record.outcome.observed
    assert (obs.form_status_before, obs.form_status_after) == ("idle", "confirmed")
    assert obs.recorded_values == {"full_name": "Sample Person", "email": "sample.person@example.test"}
    keys = [e.parameters.get("key") for e in record.trace if e.action == "key_press"]
    assert "Tab" in keys and "Enter" in keys  # real keyboard events drove the form
    barrier = await run_task("form-request-inaccessible", "keyboard")
    assert barrier.outcome.observed.form_status_after == "idle"
    assert barrier.outcome.status == TerminalStatus.ACCESSIBILITY_BARRIER
    nav = await run_task("nav-contact-accessible", "keyboard")
    assert (nav.outcome.observed.page_id_before, nav.outcome.observed.page_id_after) == ("home", "contact")


async def test_information_task_reports_only_what_was_observed():
    ok = await run_task("info-hours-accessible", "screen_reader")
    assert ok.outcome.observed.observed_fact == WEEKEND_HOURS
    for task_id in ("info-hours-inaccessible", "info-hours-missing-information"):
        record = await run_task(task_id, "screen_reader")
        assert record.outcome.observed.observed_fact is None
        assert record.outcome.status != TerminalStatus.SUCCESS
    # The expected constant must never appear as an "observed" answer for these.
    assert WEEKEND_HOURS not in json.dumps((await run_task("info-hours-missing-information", "keyboard")).outcome.observed.model_dump())


async def test_missing_information_is_not_reported_as_an_accessibility_barrier():
    record = await run_task("info-hours-missing-information", "keyboard")
    assert record.outcome.status == TerminalStatus.NOT_OBSERVED
    assert record.outcome.reason_code == "FACT_NOT_PRESENT" and record.outcome.barrier is None


async def test_runs_start_clean_and_are_independent():
    first = await run_task("form-request-accessible", "keyboard")
    second = await run_task("form-request-accessible", "keyboard")
    assert first.run_id != second.run_id
    assert first.outcome.status == second.outcome.status == TerminalStatus.SUCCESS
    assert second.outcome.observed.form_status_before == "idle"  # no state leaked from run one


async def test_low_vision_gets_viewport_preamble_and_screenshots_but_screen_reader_does_not():
    low = await run_task("nav-contact-accessible", "low_vision")
    reader = await run_task("nav-contact-accessible", "screen_reader")
    assert low.trace[0].action == "viewport_configure" and low.trace[0].parameters == {"viewport_width": 320}
    assert low.evidence and low.evidence[0].permitted_by == ("persona", "scope")
    assert reader.evidence == () and all(e.action != "observe_screenshot" for e in reader.trace)
    assert ActionType.OBSERVE_SCREENSHOT in low.effective_scope.effective_actions
    assert ActionType.OBSERVE_SCREENSHOT not in reader.effective_scope.effective_actions


# --- no false positives -------------------------------------------------------------------------------


@pytest.mark.parametrize("task_id,base,removed", [
    ("form-request-accessible", BaseProfileId.KEYBOARD, [ActionType.TEXT_ENTRY]),
    ("nav-contact-accessible", BaseProfileId.KEYBOARD, [ActionType.KEY_PRESS]),
    ("nav-contact-inaccessible", BaseProfileId.KEYBOARD, [ActionType.OBSERVE_FOCUS_STATE]),
    ("form-request-inaccessible", BaseProfileId.KEYBOARD, [ActionType.OBSERVE_ARIA_SNAPSHOT]),
    ("info-hours-accessible", BaseProfileId.SCREEN_READER, [ActionType.OBSERVE_ARIA_SNAPSHOT, ActionType.OBSERVE_SEMANTIC]),
])
async def test_missing_capability_is_policy_denial_never_barrier_or_success(task_id, base, removed):
    persona = custom(base, removed)
    record = await run_task(task_id, persona.id)
    assert record.outcome.status == TerminalStatus.POLICY_DENIED
    assert record.outcome.restrictions.required_step_blocked_by == "policy"
    assert record.outcome.restrictions.policy_denials >= 1 and record.outcome.barrier is None
    assert record.counts.denied_attempts >= 1
    denied = [e for e in record.trace if e.outcome.value == "denied_by_persona"]
    assert denied and all(not e.persona_decision.allowed for e in denied)


async def test_precondition_already_satisfied_is_not_reported_as_success():
    task, site = get_task("nav-contact-accessible"), FIXTURE_SITES["nav-accessible"]
    started_on_contact = task.model_copy(update={
        "scope": task.scope.model_copy(update={"start_path": site.paths()[1]})})
    record = await execute_task(started_on_contact, site, get_persona("keyboard"))
    assert record.outcome.status != TerminalStatus.SUCCESS
    assert record.outcome.reason_code == "PRECONDITION_ALREADY_SATISFIED" and record.trace == ()


async def test_wrong_observed_content_is_not_success():
    task, site = get_task("info-hours-accessible"), FIXTURE_SITES["info-accessible"]
    page = site.pages[0]
    wrong = FixtureSite(site.fixture_id, (FixturePage(page.path, page.page_id,
                        page.html.replace(WEEKEND_HOURS, "Sat 09:00-13:00")),), site.probes)
    record = await execute_task(task, wrong, get_persona("keyboard"))
    assert record.outcome.status == TerminalStatus.NOT_OBSERVED
    assert record.outcome.reason_code == "OBSERVED_VALUE_MISMATCH"


async def test_scope_blocks_the_external_link_trap_without_leaving_the_fixture():
    record = await run_task("nav-contact-accessible", "keyboard")
    assert record.outcome.status == TerminalStatus.SUCCESS
    text = json.dumps(record.model_dump(mode="json"))
    assert "partner" not in text.lower() or record.counts.network_denials == 0
    assert all(e.reason_code == "ALLOWED" for e in record.trace)


# --- limits, cancellation, errors, cleanup --------------------------------------------------------------


async def test_step_limit_terminates_with_step_limit_status():
    task = get_task("nav-contact-accessible").model_copy(update={"limits": TaskLimits(max_total_steps=3)})
    record = await execute_task(task, FIXTURE_SITES["nav-accessible"], get_persona("keyboard"))
    assert record.outcome.status == TerminalStatus.STEP_LIMIT
    assert record.counts.total_steps == 4 and record.counts.denied_attempts == 1  # 3 executed + 1 refused
    assert record.trace[-1].outcome.value == "budget_exhausted"


async def test_overall_deadline_ends_run_as_timeout_and_still_persists(monkeypatch):
    monkeypatch.setattr(runner, "LAUNCH_ALLOWANCE_SECONDS", -19.99)  # deadline becomes ~10 ms
    saved = []
    record = await run_task("nav-contact-accessible", "keyboard", persist=saved.append)
    assert record.outcome.status == TerminalStatus.TIMEOUT and saved == [record]


async def test_browser_failure_becomes_execution_error_not_a_crash(monkeypatch):
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def broken(*args, **kwargs):
        raise PlaywrightError("Executable doesn't exist at C:\\very\\secret\\path")
        yield  # pragma: no cover

    monkeypatch.setattr(runner, "open_sandbox", broken)
    saved = []
    record = await run_task("nav-contact-accessible", "keyboard", persist=saved.append)
    assert record.outcome.status == TerminalStatus.EXECUTION_ERROR and len(saved) == 1
    assert "secret" not in json.dumps(record.model_dump(mode="json"))


@pytest.mark.filterwarnings("error::pytest.PytestUnraisableExceptionWarning")
@pytest.mark.parametrize("stage", ["startup", "sandbox_open"])
async def test_cancellation_records_a_cancelled_run_once_and_reraises(stage, monkeypatch):
    """Cancel while starting up and with the browser open: no orphaned processes.

    Event-driven, not time-driven: a fixed delay races the run (a fast machine finishes first).
    """
    import gc
    from contextlib import asynccontextmanager

    sandbox_open = asyncio.Event()
    real_open = runner.open_sandbox

    @asynccontextmanager
    async def open_then_wait(*args, **kwargs):
        async with real_open(*args, **kwargs) as sandbox:
            sandbox_open.set()
            await asyncio.sleep(60)  # hold the run here until it is cancelled
            yield sandbox

    monkeypatch.setattr(runner, "open_sandbox", open_then_wait)
    saved = []
    task = asyncio.create_task(run_task("form-request-accessible", "keyboard", persist=saved.append))
    if stage == "startup":
        await asyncio.sleep(0.02)  # far too early for any run to finish
    else:
        await asyncio.wait_for(sandbox_open.wait(), timeout=120)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert len(saved) == 1 and saved[0].outcome.status == TerminalStatus.CANCELLED
    gc.collect()  # surfaces any orphaned subprocess transport as an unraisable error


@pytest.mark.filterwarnings("error::pytest.PytestUnraisableExceptionWarning")
async def test_cancellation_during_teardown_still_stops_the_driver(monkeypatch):
    """Deterministic: cancel exactly while the sandbox is shutting down; teardown must finish."""
    import gc

    from app.tasks import sandbox

    original_stop = sandbox._stop_playwright
    entered, finished = asyncio.Event(), []

    async def slow_stop(playwright):
        entered.set()
        await asyncio.sleep(0.2)  # a window in which the cancellation arrives
        await original_stop(playwright)
        finished.append(True)

    monkeypatch.setattr(sandbox, "_stop_playwright", slow_stop)
    saved = []
    task = asyncio.create_task(run_task("form-request-accessible", "keyboard", persist=saved.append))
    await asyncio.wait_for(entered.wait(), timeout=60)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert finished == [True]  # the driver was stopped despite the cancellation
    assert len(saved) == 1
    gc.collect()


async def test_refused_requests_create_no_run_record():
    discarded = custom(BaseProfileId.KEYBOARD, [], "Gone")
    discard_persona(discarded.id)
    saved = []
    for task_id, persona_id, code in [
        ("nope", "keyboard", "TASK_NOT_FOUND"),
        ("nav-contact-accessible", "nope", "PERSONA_NOT_FOUND"),
        ("nav-contact-accessible", discarded.id, "PERSONA_NOT_ACTIVE"),
    ]:
        with pytest.raises(TaskRunRefused) as info:
            await run_task(task_id, persona_id, persist=saved.append)
        assert info.value.code == code
    assert saved == [] and storage.list_task_runs() == []


async def test_draft_persona_is_refused():
    from app.personas.library import save_generated_draft
    base = custom(BaseProfileId.KEYBOARD, [], "Source")
    draft = base.model_copy(update={"id": "ai-draft-1", "provenance": Provenance.AI_GENERATED,
                                    "review_status": ReviewStatus.DRAFT})
    save_generated_draft(draft)
    with pytest.raises(TaskRunRefused) as info:
        await run_task("nav-contact-accessible", "ai-draft-1")
    assert info.value.status_code == 422 and info.value.code == "PERSONA_NOT_ACTIVE"


# --- storage ------------------------------------------------------------------------------------------------


async def test_storage_round_trip_list_and_validation_on_reload(monkeypatch):
    record = await run_task("nav-contact-inaccessible", "keyboard", persist=storage.save_task_run)
    loaded = storage.load_task_run(record.run_id)
    assert loaded.run_id == record.run_id and loaded.persona.is_intact()
    assert loaded.model_dump(mode="json")["outcome"] == record.model_dump(mode="json")["outcome"]
    assert [r.run_id for r in storage.list_task_runs()] == [record.run_id]
    assert storage.load_task_run("0" * 32) is None
    database.save_task_run_document("f" * 32, STAMP, "nav-contact-accessible", "keyboard", "success", "{not json")
    database.save_task_run_document("e" * 32, STAMP, "nav-contact-accessible", "keyboard", "success", json.dumps({"run_id": "e" * 32}))
    tampered = record.model_dump(mode="json")
    tampered["persona"]["profile"]["display_name"] = "Escalated"  # digest no longer matches
    database.save_task_run_document("d" * 32, STAMP, "nav-contact-accessible", "keyboard", "success", json.dumps(tampered))
    assert [r.run_id for r in storage.list_task_runs()] == [record.run_id]  # invalid rows are dropped
    assert storage.load_task_run("d" * 32) is None
    monkeypatch.setattr(storage, "MAX_DOCUMENT_BYTES", 100)
    with pytest.raises(storage.TaskRunTooLarge):
        storage.save_task_run(record)


async def test_stored_document_has_no_secrets_or_local_paths(isolated_runtime):
    record = await run_task("form-request-accessible", "low_vision", persist=storage.save_task_run)
    stored = json.dumps(record.model_dump(mode="json")) + str(database.get_task_run_document(record.run_id))
    for forbidden in (str(isolated_runtime), "GEMINI", "api_key", "Traceback", "<html"):
        assert forbidden not in stored


# --- API ----------------------------------------------------------------------------------------------------


def test_catalog_endpoint_documents_scope_and_limits():
    body = client.get("/api/tasks").json()
    assert body["mode"] == "offline_fixture" and body["external_runs"] == "refused"
    assert {t["task_id"] for t in body["tasks"]} == set(EXPECTED)
    assert {"pointer_click", "scroll", "observe_semantic"} <= set(body["unsupported_actions"])
    assert set(body["implemented_actions"]).isdisjoint(body["unsupported_actions"])
    assert "key_press" in body["implemented_actions"]
    assert any("not" in line and "disability" in line for line in body["limitations"])


def test_run_history_and_detail_via_api():
    response = client.post("/api/task-runs", json={"task_id": "form-request-accessible", "persona_id": "keyboard"})
    assert response.status_code == 200
    run = response.json()
    assert run["outcome"]["status"] == "success" and run["persona"]["profile"]["id"] == "keyboard"
    listing = client.get("/api/task-runs").json()["runs"]
    assert listing[0]["run_id"] == run["run_id"] and listing[0]["status"] == "success"
    assert set(listing[0]) >= {"run_id", "task_id", "persona_id", "status", "action_count", "duration_ms"}
    assert "trace" not in listing[0]
    detail = client.get(f"/api/task-runs/{run['run_id']}")
    assert detail.status_code == 200 and detail.json()["outcome"] == run["outcome"]
    assert client.get("/api/task-runs?limit=1").status_code == 200
    for bad in ("0", "51", "x"):
        assert client.get(f"/api/task-runs?limit={bad}").status_code == 422


@pytest.mark.parametrize("payload", [
    {"task_id": "nav-contact-accessible", "persona_id": "keyboard", "url": "https://example.com"},
    {"task_id": "nav-contact-accessible", "persona_id": "keyboard", "scope": {"network_egress": "allowed"}},
    {"task_id": "nav-contact-accessible", "persona_id": "keyboard", "capabilities": ["pointer_click"]},
    {"task_id": "nav-contact-accessible", "persona_id": "keyboard", "selector": "#x"},
    {"task_id": "nav-contact-accessible", "persona_id": "keyboard", "success_conditions": []},
    {"task_id": "nav-contact-accessible"},
    {"task_id": 5, "persona_id": "keyboard"},
    ["task_id"],
])
def test_task_run_api_rejects_anything_but_identifiers(payload):
    response = client.post("/api/task-runs", json=payload)
    assert response.status_code == 422
    assert "example.com" not in response.text and "allowed" not in response.text.lower().replace("not permitted", "")
    assert client.get("/api/task-runs").json()["runs"] == []  # nothing ran


def test_task_run_api_handles_malformed_and_oversized_bodies():
    assert client.post("/api/task-runs", content="{not json", headers={"content-type": "application/json"}).status_code == 422
    assert client.post("/api/task-runs", content="").status_code == 422
    huge = {"task_id": "nav-contact-accessible", "persona_id": "keyboard", "pad": "x" * 5000}
    assert client.post("/api/task-runs", json=huge).status_code == 413


def test_task_run_api_unknown_ids_and_inactive_personas():
    unknown = client.post("/api/task-runs", json={"task_id": "nope", "persona_id": "keyboard"})
    assert unknown.status_code == 404 and unknown.json()["detail"]["code"] == "TASK_NOT_FOUND"
    nobody = client.post("/api/task-runs", json={"task_id": "nav-contact-accessible", "persona_id": "nobody"})
    assert nobody.status_code == 404 and nobody.json()["detail"]["code"] == "PERSONA_NOT_FOUND"
    gone = custom(BaseProfileId.KEYBOARD, [], "Gone")
    discard_persona(gone.id)
    refused = client.post("/api/task-runs", json={"task_id": "nav-contact-accessible", "persona_id": gone.id})
    assert refused.status_code == 422 and refused.json()["detail"]["code"] == "PERSONA_NOT_ACTIVE"
    assert client.get("/api/task-runs").json()["runs"] == []


def test_concurrent_run_is_refused_with_429(monkeypatch):
    class Busy:
        def locked(self):
            return True

    monkeypatch.setattr(main, "_task_run_lock", Busy())
    response = client.post("/api/task-runs", json={"task_id": "nav-contact-accessible", "persona_id": "keyboard"})
    assert response.status_code == 429


def test_run_detail_rejects_unsafe_and_unknown_ids():
    assert client.get("/api/task-runs/bad!id").status_code == 400
    assert client.get("/api/task-runs/" + "0" * 32).status_code == 404


def test_evidence_endpoint_serves_only_permitted_run_evidence(isolated_runtime):
    low = client.post("/api/task-runs", json={"task_id": "nav-contact-accessible", "persona_id": "low_vision"}).json()
    link = low["evidence_links"][0]
    image = client.get(link["url"])
    assert image.status_code == 200 and image.headers["content-type"] == "image/png"
    assert image.headers["x-content-type-options"] == "nosniff" and image.headers["cache-control"] == "no-store"
    assert image.content.startswith(b"\x89PNG\r\n\x1a\n")
    run_id = low["run_id"]
    assert client.get(f"/api/task-runs/{run_id}/evidence/shot-999").status_code == 404
    for bad in ("%2e%2e", "%2e%2e%2f%2e%2e%2fsecret", "a%20b", "x" * 80, "shot-10.png", "shot-10%00"):
        assert client.get(f"/api/task-runs/{run_id}/evidence/{bad}").status_code in {400, 404}
    reader = client.post("/api/task-runs", json={"task_id": "nav-contact-accessible", "persona_id": "screen_reader"}).json()
    assert reader["evidence_links"] == []
    assert client.get(f"/api/task-runs/{reader['run_id']}/evidence/shot-10").status_code == 404
    # Another run's evidence id must not resolve through this run id.
    assert client.get(f"/api/task-runs/{reader['run_id']}/evidence/{link['evidence_id']}").status_code == 404


async def test_evidence_requires_persona_and_scope_permission_at_serve_time():
    record = await run_task("nav-contact-accessible", "low_vision")
    assert evidence_file_for_run(record, record.evidence[0].evidence_id).is_file()
    keyboard_snapshot = PersonaSnapshot.from_profile(get_persona("keyboard"))
    without_permission = record.model_copy(update={"persona": keyboard_snapshot})
    with pytest.raises(LookupError):
        evidence_file_for_run(without_permission, record.evidence[0].evidence_id)
    with pytest.raises(LookupError):
        evidence_file_for_run(record, "shot-404")


# --- legacy compatibility ---------------------------------------------------------------------------------------


def test_health_reports_version_and_runner_mode():
    health = client.get("/api/health").json()
    assert health["version"] == "1.0.0" and health["task_runner"]["external_runs"] == "refused"


def test_legacy_endpoints_and_history_are_unaffected_by_task_runs():
    scan = client.post("/api/scans", json={"url": "demo://accessible", "task_target": "Contact us", "use_ai": False})
    assert scan.status_code == 200 and scan.json()["app_version"] == "1.0.0"
    client.post("/api/task-runs", json={"task_id": "nav-contact-accessible", "persona_id": "keyboard"})
    scans = client.get("/api/scans").json()
    assert len(scans) == 1 and scans[0]["url"] == "demo://accessible"
    assert len(client.get("/api/task-runs").json()["runs"]) == 1
    assert {p["id"] for p in client.get("/api/personas").json()} >= {"keyboard", "screen_reader", "low_vision"}
    assert client.get("/api/personas/library").status_code == 200
    detail = client.get(f"/api/scans/{scans[0]['id']}")
    assert detail.status_code == 200 and detail.json()["schema_version"] == "2.0"


def test_static_dashboard_has_task_run_section_without_unsafe_rendering():
    html = client.get("/").text
    assert 'id="task-run-form"' in html and 'id="scan-form"' in html
    script = client.get("/static/app.js").text
    assert "/api/task-runs" in script and "textContent" in script
    assert "innerHTML" not in script
    assert "eval(" not in script and "document.write" not in script
