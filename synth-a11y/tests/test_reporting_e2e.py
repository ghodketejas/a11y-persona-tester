"""End-to-end offline report from fixture scans and task runs."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ai_fakes import ObservationDrivenProvider
from app import database
from app.main import app
from app.reporting.contracts import ReportRequest
from app.reporting.exports import export_csv_findings, export_html, export_json
from app.reporting.service import build_results_report
from app.reporting.storage import save_results_report
from app.tasks import storage
from app.tasks.runner import run_task
from app.tasks.storage import load_task_run

pytestmark = pytest.mark.usefixtures("isolated_runtime")
client = TestClient(app)


@pytest.mark.asyncio
async def test_end_to_end_offline_report_sample():
    scan_in = client.post(
        "/api/scans", json={"url": "demo://inaccessible", "task_target": "Contact us"}
    )
    scan_ok = client.post(
        "/api/scans", json={"url": "demo://accessible", "task_target": "Contact us"}
    )
    assert scan_in.status_code == scan_ok.status_code == 200
    assert scan_in.json()["summary"]["legacy_issue_count"] == 7
    assert scan_in.json()["summary"]["combined_finding_rows"] == 14
    assert scan_in.json()["summary"]["axe_violations"] == 6
    assert scan_ok.json()["summary"]["legacy_issue_count"] == 0

    det_barrier = await run_task(
        "form-request-inaccessible", "keyboard", persist=storage.save_task_run
    )
    det_success = await run_task(
        "form-request-accessible", "keyboard", persist=storage.save_task_run
    )
    ai_barrier = await run_task(
        "form-request-inaccessible",
        "low_vision",
        persist=storage.save_task_run,
        planner_mode="ai",
        provider=ObservationDrivenProvider(),
    )
    assert ai_barrier.agent.provenance == "injected_test_double"

    data_path = Path(__file__).parent / "data" / "task_run_v0_4_0.json"
    legacy_doc = json.loads(data_path.read_text(encoding="utf-8"))
    database.save_task_run_document(
        run_id=legacy_doc["run_id"],
        created_at=legacy_doc["created_at"],
        task_id=legacy_doc["task"]["task_id"],
        persona_id=legacy_doc["persona"]["profile"]["id"],
        status=legacy_doc["outcome"]["status"],
        document=json.dumps(legacy_doc),
    )
    legacy = load_task_run(legacy_doc["run_id"])
    assert legacy is not None
    assert legacy.schema_version == "1.0"
    assert legacy.app_version == "0.4.0"

    request = ReportRequest(
        scan_ids=[scan_in.json()["id"], scan_ok.json()["id"]],
        task_run_ids=[
            det_barrier.run_id,
            det_success.run_id,
            ai_barrier.run_id,
            legacy.run_id,
        ],
        persist=True,
    )
    report = build_results_report(request)
    save_results_report(report)

    assert report["app_version"] == "0.7.0"
    assert report["source_finding_count"] >= 14
    assert report["deduplicated_group_count"] >= 1
    assert report["metrics"]["completion"]["numerator"] == 1
    assert report["metrics"]["completion"]["denominator"] == 4
    assert report["metrics"]["outcome_counts"]["success"] == 1
    assert report["metrics"]["outcome_counts"]["accessibility_barrier"] >= 2
    assert "P1" in {item["priority"] for item in report["priorities"]}
    assert any(item["status"] == "no_link" for item in report["associations"])
    assert report["recommendations"]
    assert "deferred" in report["import_policy"].lower()

    json_bytes = export_json(report)
    html = export_html(report)
    csv_text = export_csv_findings(report)
    reloaded = json.loads(json_bytes.decode("utf-8"))
    assert reloaded["metrics"]["completion"] == report["metrics"]["completion"]
    assert "1/4" in html or "numerator" in json_bytes.decode("utf-8")
    assert "legacy" in csv_text or "task_verifier" in csv_text

    fetched = client.get(f"/api/reports/{report['report_id']}")
    assert fetched.status_code == 200
    exported = client.get(f"/api/reports/{report['report_id']}/export?format=json")
    assert exported.status_code == 200
    assert exported.json()["metrics"]["completion"] == report["metrics"]["completion"]
