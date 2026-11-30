"""Pre-specified Checkpoint 9 metrics. Pure functions over already recorded rows.

Rates use the definitions in the private protocol. A zero denominator is
``None`` (not zero and not a pass). ``not_observed`` is never a site violation.
"""
from __future__ import annotations

from statistics import median

REFERENCE_STATUSES = ("success", "accessibility_barrier", "not_observed")
BARRIER_OBSERVED = frozenset({"success", "accessibility_barrier"})
SITE_EVALUABLE = frozenset(REFERENCE_STATUSES)

# Scanner rule id -> manual item. Form labels are resolved with the target text.
_DIRECT_RULES = {
    "html-lang": "M1",
    "html-has-lang": "M1",
    "image-alt": "M2",
    "heading-order": "M5",
    "custom-control": "M6",
    "horizontal-overflow": "M8",
}
_FORM_RULES = frozenset({"form-label", "label"})
MANUAL_ITEMS = ("M1", "M2", "M3", "M4", "M5", "M6", "M7", "M8")


def provenance_labels(values: list[object]) -> dict:
    """Separate real provenance strings from deterministic rows that have no agent block.

    Deterministic rows store ``planner_provenance`` as null. Sorting that mix
    with live or test-double labels raises ``TypeError``; only strings are ordered.
    """
    recorded = sorted({value for value in values if isinstance(value, str)})
    return {
        "recorded": recorded,
        "deterministic_without_agent_metadata": sum(value is None for value in values),
    }


def saved_report_fields(report: dict) -> dict:
    """Fields the offline summary needs from a saved report. Null provenance is valid."""
    associations = report.get("associations") or []
    runs = (report.get("provenance") or {}).get("task_runs") or []
    labels = provenance_labels([
        item.get("planner_provenance") if isinstance(item, dict) else None
        for item in runs
    ])
    statuses = sorted({
        item.get("status")
        for item in associations
        if isinstance(item, dict) and isinstance(item.get("status"), str)
    })
    selection = report.get("selection") or {}
    return {
        "saved": True,
        "report_id": report.get("report_id"),
        "schema_version": report.get("schema_version"),
        "app_version": report.get("app_version"),
        "loaded_task_runs": len(selection.get("loaded_task_run_ids") or []),
        "loaded_scans": len(selection.get("loaded_scan_ids") or []),
        "omissions": len(selection.get("omissions") or []),
        "association_statuses": statuses,
        "task_run_provenances": labels["recorded"],
        "deterministic_rows_without_agent_metadata": labels[
            "deterministic_without_agent_metadata"
        ],
    }


def rate(numerator: int, denominator: int) -> float | None:
    """Return numerator/denominator, or None when the denominator is empty."""
    if denominator == 0:
        return None
    return numerator / denominator


def _rows(rows: list[dict], cohort: str) -> list[dict]:
    return [row for row in rows if row.get("cohort") == cohort]


def agreement(rows: list[dict], cohort: str) -> dict:
    """Exact terminal-status agreement over every attempted row in the cohort."""
    selected = _rows(rows, cohort)
    matched = sum(1 for row in selected if row.get("observed_status") == row.get("reference_status"))
    evaluable = [
        row for row in selected if row.get("observed_status") in SITE_EVALUABLE
    ]
    evaluable_matched = sum(
        1 for row in evaluable if row.get("observed_status") == row.get("reference_status")
    )
    return {
        "attempted": len(selected),
        "matched": matched,
        "agreement": rate(matched, len(selected)),
        "evaluable_outcomes": len(evaluable),
        "evaluable_matched": evaluable_matched,
        "evaluable_agreement": rate(evaluable_matched, len(evaluable)),
        "excluded_from_evaluable": len(selected) - len(evaluable),
    }


def outcome_distribution(rows: list[dict], cohort: str) -> dict:
    selected = _rows(rows, cohort)
    counts: dict[str, int] = {}
    for row in selected:
        status = str(row.get("observed_status") or "missing")
        counts[status] = counts.get(status, 0) + 1
    return {"attempted": len(selected), "counts": counts}


def confusion_matrix(rows: list[dict], cohort: str) -> dict:
    """Reference status by observed status. Anything outside the three labels is other."""
    matrix = {
        reference: {column: 0 for column in (*REFERENCE_STATUSES, "other")}
        for reference in REFERENCE_STATUSES
    }
    for row in _rows(rows, cohort):
        reference = row.get("reference_status")
        if reference not in matrix:
            continue
        observed = row.get("observed_status")
        column = observed if observed in REFERENCE_STATUSES else "other"
        matrix[reference][column] += 1
    return matrix


def barrier_detection(rows: list[dict], cohort: str) -> dict:
    """Task-level barrier detection. ``not_observed`` and non-site outcomes are excluded."""
    true_positive = false_positive = false_negative = true_negative = 0
    excluded: dict[str, int] = {}
    for row in _rows(rows, cohort):
        reference = row.get("reference_status")
        observed = row.get("observed_status")
        if reference == "not_observed":
            excluded["reference_not_observed"] = excluded.get("reference_not_observed", 0) + 1
            continue
        if reference not in {"success", "accessibility_barrier"}:
            key = f"reference_{reference}"
            excluded[key] = excluded.get(key, 0) + 1
            continue
        if observed not in BARRIER_OBSERVED:
            key = f"observed_{observed}"
            excluded[key] = excluded.get(key, 0) + 1
            continue
        if reference == "accessibility_barrier" and observed == "accessibility_barrier":
            true_positive += 1
        elif reference == "success" and observed == "accessibility_barrier":
            false_positive += 1
        elif reference == "accessibility_barrier" and observed == "success":
            false_negative += 1
        else:
            true_negative += 1
    return {
        "true_positive": true_positive,
        "false_positive": false_positive,
        "false_negative": false_negative,
        "true_negative": true_negative,
        "excluded": excluded,
        "precision": rate(true_positive, true_positive + false_positive),
        "recall": rate(true_positive, true_positive + false_negative),
        "false_positive_rate": rate(false_positive, false_positive + true_negative),
        "false_negative_rate": rate(false_negative, false_negative + true_positive),
        "conditional_on": (
            "Only runs whose reference is success or accessibility_barrier and whose "
            "observed status is one of those two. not_observed, planner_error, timeouts, "
            "and policy or scope denials are excluded. These rates are not overall agreement "
            "and do not describe a test double as a live model."
        ),
    }


def timing_summary(values: list[int | float]) -> dict:
    if not values:
        return {"n": 0, "median": None, "minimum": None, "maximum": None}
    ordered = sorted(values)
    return {
        "n": len(ordered),
        "median": median(ordered),
        "minimum": ordered[0],
        "maximum": ordered[-1],
    }


def map_scan_row(rule_id: str, target: str, result_kind: str) -> str | None:
    """Map one engine row to a pre-specified manual item, or None if unmapped.

    Incomplete contrast is never a match and never a pass.
    """
    if rule_id == "color-contrast":
        if result_kind != "violation":
            return None
        return "M7"
    if rule_id in _FORM_RULES:
        haystack = target.casefold()
        mentions_name = "full-name" in haystack
        mentions_email = "email" in haystack
        if mentions_name and mentions_email:
            return "M3+M4"
        if mentions_name:
            return "M3"
        if mentions_email:
            return "M4"
        return None
    return _DIRECT_RULES.get(rule_id)


def scanner_detection(inaccessible_rows: list[dict], accessible_rows: list[dict]) -> dict:
    """Row-level detection against M1–M8. Unmapped rows stay outside the rates."""
    def classified(rows: list[dict]) -> tuple[list[str], list[dict]]:
        matched: list[str] = []
        unmapped: list[dict] = []
        for row in rows:
            item = map_scan_row(
                str(row.get("rule_id") or ""),
                str(row.get("target") or ""),
                str(row.get("result_kind") or "violation"),
            )
            if item is None:
                unmapped.append(row)
            else:
                matched.append(item)
        return matched, unmapped

    inaccessible_matched, inaccessible_unmapped = classified(inaccessible_rows)
    accessible_matched, accessible_unmapped = classified(accessible_rows)
    covered = set()
    for item in inaccessible_matched:
        covered.update(item.split("+"))
    false_negative_items = [item for item in MANUAL_ITEMS if item not in covered]
    true_positive_rows = len(inaccessible_matched)
    false_positive_rows = len(accessible_matched)
    return {
        "unit": "engine_row",
        "manual_items": list(MANUAL_ITEMS),
        "inaccessible_matched_items": inaccessible_matched,
        "accessible_matched_items": accessible_matched,
        "unique_items_covered": sorted(covered),
        "unique_items_missed": false_negative_items,
        "true_positive_rows": true_positive_rows,
        "false_positive_rows": false_positive_rows,
        "false_negative_items": len(false_negative_items),
        "unmapped_inaccessible_rows": len(inaccessible_unmapped),
        "unmapped_accessible_rows": len(accessible_unmapped),
        "row_precision": rate(true_positive_rows, true_positive_rows + false_positive_rows),
        "unique_recall": rate(len(covered), len(MANUAL_ITEMS)),
        "note": (
            "Unique recall uses the eight pre-specified items as the denominator. "
            "Unmapped engine rows are excluded from precision. Incomplete checks are not rows here."
        ),
    }
