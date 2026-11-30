"""Reporting API: generate, export, persist, adversarial bounds, no side effects."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app import database
from app.agent import config as agent_config
from app.main import app
from app.tasks import storage
from app.tasks.runner import run_task

pytestmark = pytest.mark.usefixtures("isolated_runtime")
client = TestClient(app)


@pytest.mark.asyncio
async def test_generate_report_from_stored_runs_and_export(monkeypatch):
    calls = {"provider": 0}

    def boom(*_args, **_kwargs):
        calls["provider"] += 1
        raise AssertionError("reporting must not construct a provider")

    monkeypatch.setattr(agent_config.AgentSettings, "create_provider", boom)

    record = await run_task("nav-contact-inaccessible", "keyboard", persist=storage.save_task_run)
    scan = client.post("/api/scans", json={"url": "demo://inaccessible", "task_target": "Contact us"})
    assert scan.status_code == 200
    scan_id = scan.json()["id"]

    generated = client.post(
        "/api/reports/generate",
        json={"scan_ids": [scan_id], "task_run_ids": [record.run_id], "persist": False},
    )
    assert generated.status_code == 200
    body = generated.json()
    assert body["schema_version"] == "1.0"
    assert body["app_version"] == "0.9.0"
    assert scan_id in body["selection"]["loaded_scan_ids"]
    assert record.run_id in body["selection"]["loaded_task_run_ids"]
    assert body["metrics"]["completion"]["denominator"] == 1
    assert body["source_finding_count"] >= 1
    assert any(item["status"] == "no_link" for item in body["associations"])
    assert calls["provider"] == 0

    for fmt, content_type in (
        ("json", "application/json"),
        ("html", "text/html"),
        ("csv", "text/csv"),
    ):
        exported = client.post(
            "/api/reports/export",
            json={"scan_ids": [scan_id], "task_run_ids": [record.run_id], "format": fmt},
        )
        assert exported.status_code == 200
        assert content_type in exported.headers["content-type"]
        assert "synth-a11y-report." in exported.headers["content-disposition"]
        assert "nosniff" in exported.headers.get("x-content-type-options", "")


@pytest.mark.asyncio
async def test_persist_and_reload_fails_closed_on_stale_membership():
    record = await run_task("form-request-accessible", "keyboard", persist=storage.save_task_run)
    created = client.post(
        "/api/reports",
        json={"task_run_ids": [record.run_id], "persist": True},
    )
    assert created.status_code == 200
    report_id = created.json()["report_id"]
    loaded = client.get(f"/api/reports/{report_id}")
    assert loaded.status_code == 200
    assert loaded.json()["report_id"] == report_id

    # Remove the underlying run document to stale the membership.
    conn = database._connect()
    try:
        conn.execute("DELETE FROM task_runs WHERE id=?", (record.run_id,))
        conn.commit()
    finally:
        conn.close()
    stale = client.get(f"/api/reports/{report_id}")
    assert stale.status_code == 409


def test_empty_selection_and_missing_ids():
    empty = client.post("/api/reports/generate", json={})
    assert empty.status_code == 200
    assert empty.json()["metrics"]["completion"]["available"] is False

    missing = client.post(
        "/api/reports/generate",
        json={"scan_ids": ["missingid01234567890123456789012"], "task_run_ids": []},
    )
    assert missing.status_code == 200
    omissions = missing.json()["selection"]["omissions"]
    assert omissions and omissions[0]["reason"] == "missing_or_unreadable"


def test_rejects_oversized_and_invalid_bodies():
    too_many = client.post(
        "/api/reports/generate",
        json={"scan_ids": [f"id{i:030d}" for i in range(21)]},
    )
    assert too_many.status_code == 422

    huge = client.post(
        "/api/reports/generate",
        content=b"{" + b"\"scan_ids\":[] ," * 10000 + b"}",
        headers={"content-type": "application/json"},
    )
    assert huge.status_code in {413, 422}

    pathish = client.post(
        "/api/reports/generate",
        json={"scan_ids": ["../etc/passwd"], "task_run_ids": []},
    )
    assert pathish.status_code == 422


def test_health_advertises_reporting_contract():
    health = client.get("/api/health").json()
    assert health["version"] == "0.9.0"
    assert health["reporting"]["schema_version"] == "1.0"
    assert health["reporting"]["import"] == "deferred"


def test_saved_report_list_is_metadata_only_and_marks_corrupt_rows():
    created = client.post("/api/reports", json={"persist": True})
    assert created.status_code == 200
    report_id = created.json()["report_id"]
    listed = client.get("/api/reports")
    assert listed.status_code == 200
    body = listed.json()
    assert body["limit"] == 20
    row = body["reports"][0]
    assert row["report_id"] == report_id
    assert row["readable"] is True
    assert row["schema_version"] == "1.0"
    assert "document" not in row
    assert "findings" not in row
    assert "recommendations" not in row

    conn = database._connect()
    try:
        conn.execute(
            "INSERT INTO results_reports(id, created_at, document) VALUES(?,?,?)",
            ("corruptreport01", "2020-01-01T00:00:00+00:00", "{"),
        )
        conn.commit()
    finally:
        conn.close()
    again = client.get("/api/reports?limit=30").json()["reports"]
    corrupt = next(item for item in again if item["report_id"] == "corruptreport01")
    assert corrupt["readable"] is False
    assert corrupt["error"] == "unreadable_document"
    assert client.get("/api/reports?limit=0").status_code == 422
    assert client.get("/api/reports?limit=31").status_code == 422
    only = client.get("/api/reports?limit=1").json()
    assert len(only["reports"]) == 1
    assert only["reports"][0]["report_id"] == report_id


def test_ui_includes_results_reporting_controls():
    page = client.get("/")
    assert page.status_code == 200
    assert "History and exports" in page.text
    assert "report-generate-btn" in page.text
    assert "v0.9.0" in page.text
