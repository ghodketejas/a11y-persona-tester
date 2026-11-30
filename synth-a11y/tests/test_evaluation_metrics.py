"""Checkpoint 9 metric definitions and the offline command's safety gate."""
from __future__ import annotations

from scripts.cohorts import relabelled_submit_html, renamed_link_html, reordered_form_html
from scripts.evaluate_offline import refuse_live
from scripts.evaluation_metrics import (
    agreement,
    barrier_detection,
    confusion_matrix,
    map_scan_row,
    rate,
    scanner_detection,
)
from tests.test_ai_planner import RELABELLED_SUBMIT, RENAMED_LINK, REORDERED_FORM


def test_live_flag_is_refused():
    assert refuse_live(["matrix", "--live", "--labels", "x", "--output", "y"])
    assert not refuse_live(["matrix", "--labels", "x", "--output", "y"])


def test_adaptive_markup_matches_the_reviewed_cases():
    assert reordered_form_html() == REORDERED_FORM
    assert relabelled_submit_html() == RELABELLED_SUBMIT
    assert renamed_link_html() == RENAMED_LINK


def test_agreement_keeps_every_attempt_in_the_denominator():
    rows = [
        {"cohort": "deterministic", "reference_status": "success", "observed_status": "success"},
        {"cohort": "deterministic", "reference_status": "success", "observed_status": "harness_error"},
        {"cohort": "injected_test_double", "reference_status": "success", "observed_status": "success"},
    ]
    result = agreement(rows, "deterministic")
    assert result["attempted"] == 2
    assert result["matched"] == 1
    assert result["agreement"] == 0.5
    assert result["evaluable_outcomes"] == 1
    assert result["excluded_from_evaluable"] == 1


def test_barrier_detection_excludes_not_observed_and_planner_errors():
    rows = [
        {"cohort": "deterministic", "reference_status": "accessibility_barrier",
         "observed_status": "accessibility_barrier"},
        {"cohort": "deterministic", "reference_status": "success", "observed_status": "success"},
        {"cohort": "deterministic", "reference_status": "success", "observed_status": "accessibility_barrier"},
        {"cohort": "deterministic", "reference_status": "accessibility_barrier", "observed_status": "success"},
        {"cohort": "deterministic", "reference_status": "not_observed", "observed_status": "not_observed"},
        {"cohort": "deterministic", "reference_status": "success", "observed_status": "planner_error"},
    ]
    result = barrier_detection(rows, "deterministic")
    assert (result["true_positive"], result["false_positive"], result["false_negative"], result["true_negative"]) == (
        1, 1, 1, 1
    )
    assert result["precision"] == 0.5
    assert result["recall"] == 0.5
    assert result["excluded"]["reference_not_observed"] == 1
    assert result["excluded"]["observed_planner_error"] == 1
    assert "not overall agreement" in result["conditional_on"]
    matrix = confusion_matrix(rows, "deterministic")
    assert matrix["not_observed"]["not_observed"] == 1
    assert matrix["success"]["other"] == 1


def test_empty_denominator_is_not_a_pass():
    assert rate(0, 0) is None
    assert barrier_detection([], "deterministic")["precision"] is None


def test_provenance_labels_tolerate_deterministic_rows():
    from scripts.evaluation_metrics import provenance_labels, saved_report_fields

    labels = provenance_labels([None, "injected_test_double", None])
    assert labels["recorded"] == ["injected_test_double"]
    assert labels["deterministic_without_agent_metadata"] == 2
    # The old summary sorted this set and raised TypeError.
    fields = saved_report_fields({
        "report_id": "abc" + "0" * 29,
        "schema_version": "1.0",
        "app_version": "0.9.0",
        "selection": {
            "loaded_task_run_ids": ["a" * 32, "b" * 32],
            "loaded_scan_ids": ["c" * 32],
            "omissions": [],
        },
        "associations": [
            {"status": "no_link"},
            {"status": None},
        ],
        "provenance": {"task_runs": [
            {"planner_provenance": None},
            {"planner_provenance": "injected_test_double"},
        ]},
    })
    assert fields["association_statuses"] == ["no_link"]
    assert fields["task_run_provenances"] == ["injected_test_double"]
    assert fields["deterministic_rows_without_agent_metadata"] == 1
    assert fields["loaded_task_runs"] == 2


def test_scanner_mapping_keeps_incomplete_contrast_out_and_splits_labels():
    assert map_scan_row("color-contrast", "#promo", "incomplete") is None
    assert map_scan_row("color-contrast", "#promo", "violation") == "M7"
    assert map_scan_row("label", "input#full-name", "violation") == "M3"
    assert map_scan_row("form-label", "input#email", "violation") == "M4"
    assert map_scan_row("html-has-lang", "html", "violation") == "M1"
    assert map_scan_row("region", "body", "violation") is None
    detection = scanner_detection(
        [
            {"rule_id": "html-lang", "target": "html", "result_kind": "violation"},
            {"rule_id": "html-has-lang", "target": "html", "result_kind": "violation"},
            {"rule_id": "image-alt", "target": "img", "result_kind": "violation"},
        ],
        [{"rule_id": "image-alt", "target": "img", "result_kind": "violation"}],
    )
    assert detection["unique_items_covered"] == ["M1", "M2"]
    assert detection["false_positive_rows"] == 1
    assert detection["true_positive_rows"] == 3
    assert detection["unmapped_inaccessible_rows"] == 0
    assert "M3" in detection["unique_items_missed"]
