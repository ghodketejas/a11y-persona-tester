"""Normalization and selection behavior for Checkpoint 7 reports."""
from __future__ import annotations

import pytest

from app.reporting.contracts import ReportRequest
from app.reporting.normalize import normalize_page_key, normalize_scan_findings, normalize_selection
from app.reporting.selection import load_selection
from app.reporting.service import build_results_report
from app.tasks.models import TerminalStatus
from app.tasks.runner import run_task
from app.tasks import storage

pytestmark = pytest.mark.usefixtures("isolated_runtime")


def test_page_key_strips_fragments_and_keeps_demo_urls():
    assert normalize_page_key("demo://inaccessible#x") == "demo://inaccessible"
    assert normalize_page_key("fixture:nav/home.html") == "fixture:nav/home.html"
    assert normalize_page_key("") == "unknown:"


def test_page_key_preserves_query_and_path_distinctions():
    assert normalize_page_key("https://ex.test/a?id=1") != normalize_page_key(
        "https://ex.test/a?id=2"
    )
    assert normalize_page_key("https://ex.test/a") != normalize_page_key("https://ex.test/a/")
    # Same query with only a fragment difference is still one page.
    assert normalize_page_key("https://ex.test/a?b=1&c=2") == normalize_page_key(
        "https://ex.test/a?b=1&c=2#frag"
    )


def test_query_order_and_encoding_stay_distinct_without_equivalence_evidence():
    """Order and encoding are not treated as the same page just because the names match."""
    base = "https://ex.test/a?b=1&c=2"
    assert normalize_page_key(base) != normalize_page_key("https://ex.test/a?c=2&b=1")
    assert normalize_page_key("https://ex.test/items?tag=a&tag=b") != normalize_page_key(
        "https://ex.test/items?tag=b&tag=a"
    )
    assert normalize_page_key("https://ex.test/q?term=a+b") != normalize_page_key(
        "https://ex.test/q?term=a%20b"
    )
    assert normalize_page_key("https://ex.test/q?term=a%2Fb") != normalize_page_key(
        "https://ex.test/q?term=a/b"
    )


def test_uncertain_targets_stay_distinct():
    scan = {
        "id": "a" * 32,
        "url": "demo://inaccessible",
        "issues": [
            {"id": "image-alt", "source": "legacy", "impact": "serious", "title": "A", "selector": ""},
            {"id": "image-alt", "source": "legacy", "impact": "serious", "title": "B", "selector": "unknown"},
        ],
        "evidence": [],
    }
    findings = normalize_scan_findings(scan)
    assert findings[0].target_uncertain and findings[1].target_uncertain
    assert findings[0].target_key != findings[1].target_key
    assert findings[0].target_digest != findings[1].target_digest


def test_non_barrier_outcomes_are_not_findings():
    # Synthetic empty selection path: no runs → no findings.
    result = normalize_selection([], [])
    assert result.findings == []
    assert result.skipped_non_barrier_outcomes == {}


@pytest.mark.asyncio
async def test_missing_and_duplicate_ids_become_omissions():
    record = await run_task("nav-contact-accessible", "keyboard", persist=storage.save_task_run)
    selected = load_selection(
        scan_ids=["missing-scan-id", "missing-scan-id"],
        task_run_ids=[record.run_id, record.run_id, "missing-run-id"],
    )
    reasons = {(item.kind, item.reason) for item in selected.omissions}
    assert ("scan", "duplicate_id_ignored") in reasons
    assert ("scan", "missing_or_unreadable") in reasons
    assert ("task_run", "duplicate_id_ignored") in reasons
    assert ("task_run", "missing_corrupt_or_unsupported") in reasons
    assert selected.loaded_task_run_ids == [record.run_id]


@pytest.mark.asyncio
async def test_barrier_normalizes_and_success_does_not():
    barrier = await run_task("nav-contact-inaccessible", "keyboard", persist=storage.save_task_run)
    success = await run_task("nav-contact-accessible", "keyboard", persist=storage.save_task_run)
    result = normalize_selection([], [barrier, success])
    assert len(result.findings) == 1
    assert result.findings[0].kind == "task_barrier"
    assert result.findings[0].rule_id == barrier.outcome.barrier.kind.value
    assert result.skipped_non_barrier_outcomes[TerminalStatus.SUCCESS.value] == 1


def test_empty_selection_report_has_unavailable_completion():
    report = build_results_report(ReportRequest(scan_ids=[], task_run_ids=[]))
    assert report["metrics"]["completion"]["available"] is False
    assert report["metrics"]["completion"]["denominator"] == 0
    assert report["source_finding_count"] == 0
    assert "deferred" in report["import_policy"].lower()
