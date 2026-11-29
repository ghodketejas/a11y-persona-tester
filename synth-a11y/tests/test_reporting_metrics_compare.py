"""Metrics denominators and matched comparisons."""
from __future__ import annotations

import pytest

from app.reporting.compare import compare_personas, compare_planners
from app.reporting.contracts import ReportRequest
from app.reporting.metrics import compute_task_metrics
from app.reporting.service import build_results_report
from ai_fakes import ObservationDrivenProvider
from app.tasks import storage
from app.tasks.runner import run_task

pytestmark = pytest.mark.usefixtures("isolated_runtime")

EXPECTED = {
    "nav-contact-accessible": "success",
    "nav-contact-inaccessible": "accessibility_barrier",
    "form-request-accessible": "success",
    "form-request-inaccessible": "accessibility_barrier",
    "info-hours-accessible": "success",
    "info-hours-inaccessible": "accessibility_barrier",
    "info-hours-missing-information": "not_observed",
}


async def ai_run(task_id, persona_id="keyboard", persist=None):
    provider = ObservationDrivenProvider()
    record = await run_task(
        task_id, persona_id, persist=persist, planner_mode="ai", provider=provider
    )
    return record, provider


@pytest.mark.asyncio
async def test_completion_denominator_includes_all_attempts():
    success = await run_task("nav-contact-accessible", "keyboard", persist=storage.save_task_run)
    barrier = await run_task("nav-contact-inaccessible", "keyboard", persist=storage.save_task_run)
    metrics = compute_task_metrics([success, barrier])
    assert metrics["completion"]["numerator"] == 1
    assert metrics["completion"]["denominator"] == 2
    assert metrics["completion"]["available"] is True
    assert metrics["outcome_counts"]["success"] == 1
    assert metrics["outcome_counts"]["accessibility_barrier"] == 1
    assert metrics["cohorts_by_planner_provenance"]["deterministic"]["attempted"] == 2


@pytest.mark.asyncio
async def test_zero_denominator_and_mixed_provenance_cohorts():
    empty = compute_task_metrics([])
    assert empty["completion"]["available"] is False
    assert empty["completion"]["value"] is None

    det = await run_task("form-request-accessible", "keyboard", persist=storage.save_task_run)
    ai_record, _ = await ai_run("form-request-accessible", "keyboard", persist=storage.save_task_run)
    metrics = compute_task_metrics([det, ai_record])
    cohorts = metrics["cohorts_by_planner_provenance"]
    assert "deterministic" in cohorts
    assert "injected_test_double" in cohorts
    assert "live" not in (cohorts["injected_test_double"]["note"] or "").lower() or "not live" in (
        cohorts["injected_test_double"]["note"] or ""
    ).lower()
    assert "not live" in cohorts["injected_test_double"]["note"].lower()


@pytest.mark.asyncio
async def test_planner_comparison_pairs_matched_digest_rows():
    det = await run_task("info-hours-accessible", "screen_reader", persist=storage.save_task_run)
    ai_record, _ = await ai_run("info-hours-accessible", "screen_reader", persist=storage.save_task_run)
    comparison = compare_planners([det, ai_record])
    assert comparison["matched_rows"]
    row = comparison["matched_rows"][0]
    assert row["left_provenance"] == "deterministic"
    assert row["right_provenance"] == "injected_test_double"
    assert row["left_statuses"] == [det.outcome.status.value]
    assert row["right_statuses"] == [ai_record.outcome.status.value]


@pytest.mark.asyncio
async def test_persona_comparison_lists_unpaired_when_single_persona():
    only = await run_task("nav-contact-accessible", "keyboard", persist=storage.save_task_run)
    comparison = compare_personas([only])
    assert comparison["matched_rows"] == []
    assert comparison["unpaired"]


@pytest.mark.asyncio
async def test_offline_matrix_report_preserves_expected_statuses():
    """Partial 21+21 style check: one persona × all tasks, det + test-double."""
    run_ids = []
    for task_id in sorted(EXPECTED):
        det = await run_task(task_id, "keyboard", persist=storage.save_task_run)
        assert det.outcome.status.value == EXPECTED[task_id]
        run_ids.append(det.run_id)
        ai_record, provider = await ai_run(task_id, "keyboard", persist=storage.save_task_run)
        assert ai_record.outcome.status.value == EXPECTED[task_id]
        assert ai_record.agent.provenance == "injected_test_double"
        assert provider.requests  # test double was used; not a live provider
        run_ids.append(ai_record.run_id)

    report = build_results_report(ReportRequest(task_run_ids=run_ids))
    assert report["metrics"]["executed_attempts"] == 14
    assert report["metrics"]["completion"]["denominator"] == 14
    outcomes = {row["run_id"]: row["status"] for row in report["outcomes"]}
    assert len(outcomes) == 14
    # EXPECTED preserved for both provenances
    status_list = [row["status"] for row in report["outcomes"]]
    expected_cycle = [EXPECTED[task_id] for task_id in sorted(EXPECTED) for _ in (0, 1)]
    assert sorted(status_list) == sorted(expected_cycle)
    assert "injected_test_double" in report["metrics"]["cohorts_by_planner_provenance"]
    assert report["comparisons"]["planners"]["matched_rows"]
