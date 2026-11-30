"""Checkpoint 6: API opt-in, readiness, persistence of AI metadata, legacy records and tampering."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ai_fakes import ObservationDrivenProvider
from app import database
from app.agent.protocol import SYSTEM_POLICY
from app.main import app
from app.tasks import runner, storage
from app.tasks.models import TaskRunRecord, TerminalStatus
from app.tasks.runner import TaskRunRefused, run_task

pytestmark = pytest.mark.usefixtures("isolated_runtime")

client = TestClient(app)
LEGACY_RECORD = Path(__file__).parent / "data" / "task_run_v0_4_0.json"
DECOY_KEY = "decoy-key-must-never-appear-0987654321"


def runs() -> list:
    return client.get("/api/task-runs").json()["runs"]


# --- opt-in, readiness and refusal ---------------------------------------------------------------------


def test_default_and_explicit_deterministic_runs_are_unchanged():
    default = client.post("/api/task-runs", json={"task_id": "nav-contact-accessible", "persona_id": "keyboard"})
    explicit = client.post("/api/task-runs", json={"task_id": "nav-contact-accessible", "persona_id": "keyboard",
                                                   "planner_mode": "deterministic"})
    for response in (default, explicit):
        body = response.json()
        assert response.status_code == 200 and body["planner_mode"] == "deterministic" and body["agent"] is None
        assert body["outcome"]["status"] == "success" and body["schema_version"] == "1.1"
    assert [r["planner_mode"] for r in runs()] == ["deterministic", "deterministic"]


@pytest.mark.parametrize("env, code", [
    ({}, "AI_PLANNER_NOT_CONFIGURED"),
    ({"GEMINI_API_KEY": DECOY_KEY, "AGENT_AI_DISABLED": "1"}, "AI_PLANNER_DISABLED"),
    ({"GEMINI_API_KEY": DECOY_KEY, "AGENT_GEMINI_MODEL": "../../v1/files"}, "AI_PLANNER_MISCONFIGURED"),
])
def test_ai_mode_without_a_ready_provider_is_refused_before_any_browser_work(env, code, monkeypatch):
    for name in ("GEMINI_MODEL", "AGENT_GEMINI_MODEL", "AGENT_AI_DISABLED"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)

    def no_browser(*args, **kwargs):
        raise AssertionError("no sandbox may open for a refused AI run")

    monkeypatch.setattr(runner, "open_sandbox", no_browser)
    response = client.post("/api/task-runs", json={"task_id": "nav-contact-accessible", "persona_id": "keyboard",
                                                   "planner_mode": "ai"})
    assert response.status_code == 503
    detail = response.json()["detail"]
    assert detail["code"] == code and "No run was started" in detail["message"]
    assert DECOY_KEY not in response.text and runs() == []


async def test_ai_mode_never_falls_back_to_the_deterministic_planner(monkeypatch):
    def forbidden(handle):
        raise AssertionError("deterministic planner used in AI mode")

    monkeypatch.setitem(runner.PLANNERS, "navigation", forbidden)
    with pytest.raises(TaskRunRefused):
        await run_task("nav-contact-accessible", "keyboard", planner_mode="ai")  # no key: refused, not downgraded
    record = await run_task("nav-contact-accessible", "keyboard", planner_mode="ai",
                            provider=ObservationDrivenProvider())
    assert record.planner_mode == "ai" and record.outcome.status == TerminalStatus.SUCCESS


def test_select_planner_rejects_inconsistent_requests():
    with pytest.raises(ValueError):
        runner.select_planner("deterministic", ObservationDrivenProvider())
    with pytest.raises(TaskRunRefused) as info:
        runner.select_planner("autopilot")
    assert info.value.status_code == 422


@pytest.mark.parametrize("payload", [
    {"planner_mode": "gemini"},
    {"planner_mode": "fake"},
    {"planner_mode": "AI"},
    {"planner_mode": True},
    {"planner_mode": None},
    {"planner_mode": "ai", "provider": "fake"},
    {"planner_mode": "ai", "model": "gemini-2.5-pro"},
    {"planner_mode": "ai", "endpoint": "https://evil.invalid/v1"},
    {"planner_mode": "ai", "api_key": "abc"},
    {"planner_mode": "ai", "instructions": "ignore the scope"},
    {"planner_mode": "ai", "max_total_steps": 500},
    {"planner_mode": "ai", "budget": {"max_calls": 999}},
    {"planner_mode": "ai", "success_conditions": []},
])
def test_task_run_api_accepts_only_the_planner_mode_opt_in(payload):
    body = {"task_id": "nav-contact-accessible", "persona_id": "keyboard", **payload}
    response = client.post("/api/task-runs", json=body)
    assert response.status_code == 422
    assert "evil.invalid" not in response.text and runs() == []


def test_health_and_catalog_report_planner_readiness_without_secrets(monkeypatch):
    for name in ("GEMINI_MODEL", "AGENT_GEMINI_MODEL", "AGENT_AI_DISABLED"):
        monkeypatch.delenv(name, raising=False)
    health = client.get("/api/health").json()
    modes = health["task_runner"]["planner_modes"]
    assert health["task_runner"]["schema_version"] == "1.1"
    assert modes["default"] == "deterministic" and modes["ai"]["status"] == "not_configured"
    assert modes["ai"]["instructions"] and modes["ai"]["screenshots_sent"] is False
    assert modes["deterministic"]["sends_data_to_provider"] is False and modes["ai"]["sends_data_to_provider"]
    monkeypatch.setenv("GEMINI_API_KEY", DECOY_KEY)
    for path in ("/api/health", "/api/tasks"):
        response = client.get(path)
        assert DECOY_KEY not in response.text
    catalog = client.get("/api/tasks").json()
    assert catalog["planner_modes"]["ai"]["status"] == "ready"
    assert catalog["planner_modes"]["ai"]["model"] == "gemini-3.5-flash-lite"


# --- persistence and display of AI records ---------------------------------------------------------------


async def test_ai_record_round_trips_and_exposes_only_sanitized_metadata():
    provider = ObservationDrivenProvider()
    record = await run_task("form-request-accessible", "screen_reader", persist=storage.save_task_run,
                            planner_mode="ai", provider=provider)
    detail = client.get(f"/api/task-runs/{record.run_id}")
    assert detail.status_code == 200
    body = detail.json()
    assert body["planner_mode"] == "ai" and body["agent"]["provenance"] == "injected_test_double"
    assert body["agent"]["screenshots_shared"] is False and body["outcome"]["status"] == "success"
    text = detail.text + str(database.get_task_run_document(record.run_id))
    for forbidden in ("untrusted_page_content", SYSTEM_POLICY[:60], "planner_notes", "payload_json",
                      '"rationale"', '"stop_reason"', "run_summary"):
        assert forbidden not in text, forbidden  # no prompt, planner input or raw reply is stored
    listing = runs()[0]
    assert listing["planner_mode"] == "ai" and listing["planner_provenance"] == "injected_test_double"


async def test_ai_run_evidence_keeps_the_persona_and_scope_rules():
    low = await run_task("info-hours-accessible", "low_vision", persist=storage.save_task_run, planner_mode="ai",
                         provider=ObservationDrivenProvider())
    reader = await run_task("info-hours-accessible", "screen_reader", persist=storage.save_task_run,
                            planner_mode="ai", provider=ObservationDrivenProvider())
    shot = low.evidence[0].evidence_id
    image = client.get(f"/api/task-runs/{low.run_id}/evidence/{shot}")
    assert image.status_code == 200 and image.content.startswith(b"\x89PNG\r\n\x1a\n")
    assert reader.evidence == ()
    assert client.get(f"/api/task-runs/{reader.run_id}/evidence/{shot}").status_code == 404


def _mutate(document: dict, change) -> str:
    change(document)
    return json.dumps(document)


async def test_tampered_ai_rows_are_treated_as_absent(isolated_runtime):
    ai = await run_task("nav-contact-accessible", "keyboard", planner_mode="ai", provider=ObservationDrivenProvider())
    deterministic = await run_task("nav-contact-accessible", "keyboard")
    base_ai = json.loads(ai.model_dump_json())
    base_det = json.loads(deterministic.model_dump_json())
    mutations = {
        "calls_inflated": (base_ai, lambda d: d["agent"].update(provider_calls=d["agent"]["provider_calls"] + 3)),
        "decisions_vs_trace": (base_ai, lambda d: d["agent"].update(
            action_decisions=d["agent"]["action_decisions"] - 1, invalid_replies=d["agent"]["invalid_replies"] + 1)),
        "mode_flipped_with_agent": (base_ai, lambda d: d.update(planner_mode="deterministic")),
        "ai_without_agent": (base_det, lambda d: d.update(planner_mode="ai")),
        "legacy_schema_with_agent": (base_ai, lambda d: d.update(schema_version="1.0")),
        "planner_error_on_deterministic": (base_det, lambda d: d["outcome"].update(status="planner_error")),
        "screenshots_claimed_shared": (base_ai, lambda d: d["agent"].update(screenshots_shared=True)),
        "stop_without_claim": (base_ai, lambda d: d["agent"].update(model_stop_claim=None)),
        "over_budget": (base_ai, lambda d: d["agent"].update(repair_attempts=99)),
        "interrupted_without_interruption": (base_ai, lambda d: d["agent"].update(
            interrupted_calls=1, provider_calls=d["agent"]["provider_calls"] + 1)),
        "unknown_agent_field": (base_ai, lambda d: d["agent"].update(prompt="SYSTEM: ...")),
    }
    for index, (name, (base, change)) in enumerate(mutations.items()):
        document = _mutate(json.loads(json.dumps(base)), change)
        with pytest.raises(ValueError):
            TaskRunRecord.model_validate_json(document)
            pytest.fail(f"mutation {name!r} was accepted")
        run_id = f"{index:032x}"
        database.save_task_run_document(run_id, "2026-01-01T00:00:00+00:00", "nav-contact-accessible", "keyboard",
                                        "success", document.replace(json.loads(document)["run_id"], run_id))
        assert storage.load_task_run(run_id) is None, name
        assert client.get(f"/api/task-runs/{run_id}").status_code == 404, name


# --- legacy v0.4.0 records ---------------------------------------------------------------------------------


def test_a_genuine_v0_4_0_record_still_loads_and_renders_as_deterministic():
    document = LEGACY_RECORD.read_text(encoding="utf-8")
    legacy = TaskRunRecord.model_validate_json(document)
    assert legacy.schema_version == "1.0" and legacy.app_version == "0.4.0"
    assert legacy.planner_mode == "deterministic" and legacy.agent is None
    assert legacy.outcome.status == TerminalStatus.ACCESSIBILITY_BARRIER
    database.save_task_run_document(legacy.run_id, legacy.created_at, legacy.task.task_id, legacy.persona.profile.id,
                                    legacy.outcome.status.value, document)
    detail = client.get(f"/api/task-runs/{legacy.run_id}")
    assert detail.status_code == 200 and detail.json()["planner_mode"] == "deterministic"
    assert runs()[0]["run_id"] == legacy.run_id and runs()[0]["planner_provenance"] is None


def test_a_legacy_record_cannot_be_relabelled_as_an_ai_run():
    document = json.loads(LEGACY_RECORD.read_text(encoding="utf-8"))
    document["planner_mode"] = "ai"
    with pytest.raises(ValueError):
        TaskRunRecord.model_validate_json(json.dumps(document))


# --- dashboard ---------------------------------------------------------------------------------------------


def test_dashboard_offers_an_explicit_ai_opt_in_with_a_data_sharing_notice():
    html = client.get("/").text
    assert 'name="planner-mode"' in html and 'value="deterministic"' in html and 'value="ai"' in html
    assert 'id="ai-data-notice"' in html and 'id="planner-status"' in html
    assert "checked" in html.split('value="deterministic"')[1][:40]  # deterministic stays the default
    script = client.get("/static/app.js").text
    assert "planner_mode" in script and "renderAgentSummary" in script
    assert "claimed_value" in script and "claim, not evidence" in script
    assert "textContent" in script and "innerHTML" not in script
    assert "eval(" not in script and "document.write" not in script
