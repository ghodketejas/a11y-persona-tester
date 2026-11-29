"""Immutable saved results reports (membership frozen inside the document)."""
from __future__ import annotations

import json
from typing import Any

from .. import database
from ..scanner.evidence import is_safe_id
from .contracts import MAX_SAVED_REPORT_BYTES, REPORT_SCHEMA_VERSION
from .selection import load_selection

MAX_LISTED_REPORTS = 30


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


def _safe_id_list(values: object, cap: int) -> list[str]:
    if not isinstance(values, list):
        return []
    cleaned: list[str] = []
    for item in values:
        if isinstance(item, str) and is_safe_id(item):
            cleaned.append(item)
        if len(cleaned) >= cap:
            break
    return cleaned


def _optional_text(value: object, limit: int = 40) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or len(text) > limit:
        return None
    return text


def _optional_count(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    if value < 0 or value > 100_000:
        return None
    return value


def _summary_from_row(row: dict[str, str]) -> dict[str, Any]:
    """Metadata only. A bad document is listed as unreadable, never rebuilt."""
    report_id = row.get("id") if isinstance(row.get("id"), str) else ""
    created_at = row.get("created_at") if isinstance(row.get("created_at"), str) else ""
    unreadable = {
        "report_id": report_id,
        "created_at": created_at,
        "readable": False,
        "error": "unreadable_document",
    }
    if not is_safe_id(report_id):
        unreadable["error"] = "invalid_report_id"
        return unreadable
    try:
        report = json.loads(row.get("document") or "")
    except json.JSONDecodeError:
        return unreadable
    if not isinstance(report, dict) or report.get("report_id") != report_id:
        unreadable["error"] = "id_mismatch"
        return unreadable
    if report.get("schema_version") != REPORT_SCHEMA_VERSION:
        unreadable["error"] = "unsupported_schema"
        return unreadable
    selection = report.get("selection") if isinstance(report.get("selection"), dict) else {}
    return {
        "report_id": report_id,
        "created_at": _optional_text(report.get("created_at"), 40) or created_at,
        "readable": True,
        "schema_version": REPORT_SCHEMA_VERSION,
        "generation_version": _optional_text(report.get("generation_version"), 20),
        "app_version": _optional_text(report.get("app_version"), 20),
        "loaded_scan_ids": _safe_id_list(selection.get("loaded_scan_ids"), 20),
        "loaded_task_run_ids": _safe_id_list(selection.get("loaded_task_run_ids"), 50),
        "source_finding_count": _optional_count(report.get("source_finding_count")),
        "deduplicated_group_count": _optional_count(report.get("deduplicated_group_count")),
    }


def list_results_report_summaries(limit: int) -> list[dict[str, Any]]:
    """Bounded read-only list. Does not verify or recompute membership."""
    bounded = max(1, min(int(limit), MAX_LISTED_REPORTS))
    return [_summary_from_row(row) for row in database.list_results_report_documents(bounded)]
