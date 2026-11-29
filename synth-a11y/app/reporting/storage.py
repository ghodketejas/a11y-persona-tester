"""Immutable saved results reports (membership frozen inside the document)."""
from __future__ import annotations

import json
from typing import Any

from .. import database
from .contracts import MAX_SAVED_REPORT_BYTES, REPORT_SCHEMA_VERSION
from .selection import load_selection


class ReportStorageError(ValueError):
    pass


def save_results_report(report: dict[str, Any]) -> dict[str, Any]:
    """Persist a generated report snapshot. Existing reports are never overwritten."""
    report_id = report.get("report_id")
    created_at = report.get("created_at")
    if not isinstance(report_id, str) or not report_id:
        raise ReportStorageError("report_id is required")
    if not isinstance(created_at, str) or not created_at:
        raise ReportStorageError("created_at is required")
    if report.get("schema_version") != REPORT_SCHEMA_VERSION:
        raise ReportStorageError("unsupported report schema version")
    document = json.dumps(report, sort_keys=True, separators=(",", ":"))
    if len(document.encode("utf-8")) > MAX_SAVED_REPORT_BYTES:
        raise ReportStorageError("report document exceeds storage size limit")
    database.save_results_report_document(report_id, created_at, document)
    return report


def load_results_report(report_id: str, *, verify_membership: bool = True) -> dict[str, Any] | None:
    """Load a saved report. Fail closed if frozen membership no longer resolves."""
    document = database.get_results_report_document(report_id)
    if document is None:
        return None
    try:
        report = json.loads(document)
    except json.JSONDecodeError:
        return None
    if not isinstance(report, dict):
        return None
    if report.get("schema_version") != REPORT_SCHEMA_VERSION:
        return None
    if report.get("report_id") != report_id:
        return None
    if verify_membership:
        selection = report.get("selection") or {}
        frozen_scans = list(selection.get("loaded_scan_ids") or [])
        frozen_runs = list(selection.get("loaded_task_run_ids") or [])
        current = load_selection(frozen_scans, frozen_runs)
        if current.loaded_scan_ids != frozen_scans or current.loaded_task_run_ids != frozen_runs:
            raise ReportStorageError(
                "saved report membership is stale or incomplete; refusing silent recompute"
            )
    return report
