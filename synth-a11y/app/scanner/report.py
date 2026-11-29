"""Assemble the scan report document (schema 2.0, backward-compatible fields)."""
from __future__ import annotations

from ..personas import PERSONAS

SCHEMA_VERSION = "2.0"
APP_VERSION = "0.5.0"

# Legacy finding ids that may overlap with axe rules. We never merge them into
# one finding; counts stay separate by source to avoid double-count confusion.
OVERLAP_NOTES = {
    "html-lang": "axe:html-has-lang",
    "image-alt": "axe:image-alt",
    "form-label": "axe:label",
    "control-name": "axe:button-name / axe:link-name",
    "heading-order": "axe:heading-order",
}


def _count_impact(issues: list[dict]) -> dict:
    return {
        "serious": sum(1 for x in issues if x.get("impact") == "serious"),
        "moderate": sum(1 for x in issues if x.get("impact") == "moderate"),
        "minor": sum(1 for x in issues if x.get("impact") == "minor"),
    }


def build_report(
    *,
    url: str,
    run_id: str,
    legacy: dict,
    axe: dict,
    keyboard: dict,
    reflow: dict,
    reflow_issues: list[dict],
    semantics: dict,
    evidence: list[dict],
) -> dict:
    legacy_issues = list(legacy.get("issues") or [])
    axe_violations = list(axe.get("violations") or [])
    axe_incomplete = list(axe.get("incomplete") or [])

    # Display list: legacy + reflow heuristics + axe violations.
    # Incomplete checks are listed separately and never counted as passes or
    # as confirmed violations in impact totals.
    display_issues = legacy_issues + reflow_issues + axe_violations
    impact = _count_impact(display_issues)
    legacy_only = legacy_issues + [
        i for i in reflow_issues if i.get("id") == "horizontal-overflow"
    ]
    legacy_impact = _count_impact(legacy_only)

    axe_meta = dict(axe.get("meta") or {})
    keyboard_status = keyboard.get("probe_status") or "unknown"
    keyboard_errors = list(keyboard.get("probe_errors") or [])
    engines = {
        "legacy": legacy.get("meta") or {},
        "axe": axe_meta,
        "reflow": {"engine": "reflow", "status": "ok"},
        "keyboard": {
            "engine": "playwright-keyboard",
            # Failed probes must never be summarized as ok.
            "status": keyboard_status if keyboard_status in {"ok", "error"} else "unknown",
            "error": "; ".join(keyboard_errors) if keyboard_errors else None,
        },
        "semantics": {
            "engine": "playwright-aria-snapshot",
            "status": semantics.get("aria_snapshot_status", "unknown"),
        },
    }

    return {
        "schema_version": SCHEMA_VERSION,
        "app_version": APP_VERSION,
        "id": run_id,
        "url": url,
        "page_title": legacy.get("page_title", "(untitled)"),
        "page_lang": legacy.get("page_lang", "(missing)"),
        "summary": {
            # total_issues remains for API compatibility = combined multi-engine rows.
            "total_issues": len(display_issues),
            "combined_finding_rows": len(display_issues),
            "counts_represent_unique_violations": False,
            "count_note": (
                "total_issues / combined_finding_rows count report rows across engines. "
                "Overlapping legacy and axe findings may both appear; do not treat this "
                "as a count of unique accessibility violations."
            ),
            "serious": impact["serious"],
            "moderate": impact["moderate"],
            "minor": impact["minor"],
            "headings": legacy.get("heading_count", 0),
            "interactive_elements": legacy.get("interactive_count", 0),
            "legacy_issue_count": len(legacy_only),
            "legacy_serious": legacy_impact["serious"],
            "legacy_moderate": legacy_impact["moderate"],
            "legacy_minor": legacy_impact["minor"],
            "axe_violations": len(axe_violations),
            "axe_incomplete": len(axe_incomplete),
            "incomplete_count": len(axe_incomplete),
            "evidence_count": sum(1 for e in evidence if e.get("status") == "captured"),
        },
        "source_counts": {
            "legacy": len(legacy_only),
            "axe_violations": len(axe_violations),
            "axe_incomplete": len(axe_incomplete),
            "reflow_extra": sum(1 for i in reflow_issues if i.get("id") != "horizontal-overflow"),
            "combined_finding_rows": len(display_issues),
            "counts_represent_unique_violations": False,
            "dedupe_policy": (
                "Findings from different engines are not merged. Overlapping legacy "
                "and axe rules may describe related problems; counts remain separate "
                "by source to avoid silent double-count collapse or false consolidation. "
                "combined_finding_rows is not a unique-violation total."
            ),
            "known_overlap_hints": OVERLAP_NOTES,
        },
        "issues": display_issues,
        "incomplete": axe_incomplete,
        "engines": engines,
        "personas": PERSONAS,
        "keyboard": keyboard,
        "reflow": reflow,
        "semantics": semantics,
        "evidence": evidence,
        "evidence_policy": {
            "local_only": True,
            "sent_to_gemini": False,
            "paths_are_relative": True,
        },
        "ai_summary": None,
        "ai_status": "not_requested",
        "disclaimer": (
            "Limited automated heuristics plus axe-core rules: not WCAG certification "
            "or a substitute for tests with real assistive-technology users. Incomplete "
            "axe checks are not passes. Keyboard reachability/activation is not full "
            "task success."
        ),
    }
