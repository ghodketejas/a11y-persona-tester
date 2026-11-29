"""Export safety: XSS escaping, CSV formula neutralization, size bounds."""
from __future__ import annotations

from app.reporting.exports import export_csv_findings, export_html, export_json, neutralize_csv_cell
from app.reporting.contracts import MAX_EXPORT_BYTES
import pytest


def _minimal_report(**overrides):
    report = {
        "schema_version": "1.0",
        "generation_version": "1.0",
        "app_version": "0.6.0",
        "created_at": "2026-01-01T00:00:00+00:00",
        "selection": {
            "loaded_scan_ids": [],
            "loaded_task_run_ids": [],
            "omissions": [],
        },
        "provenance": {},
        "metrics": {
            "completion": {
                "name": "task_completion_rate",
                "numerator": 0,
                "denominator": 0,
                "available": False,
                "value": None,
            },
            "outcome_counts": {},
        },
        "finding_groups": [],
        "priorities": [],
        "recommendations": [],
        "limitations": ["Reviewed fixtures only."],
        "import_policy": "deferred",
    }
    report.update(overrides)
    return report


def test_html_escapes_untrusted_strings():
    report = _minimal_report(
        finding_groups=[
            {
                "group_id": "grp_1",
                "engine": "legacy",
                "rule_id": "x",
                "member_count": 1,
                "representative_title": "<script>alert(1)</script>",
            }
        ],
        priorities=[
            {
                "group_id": "grp_1",
                "priority": "P4",
                "severity": "minor",
                "explanation": "a <b>claim</b> & more",
            }
        ],
        recommendations=[
            {
                "recommendation_id": "rec_1",
                "title": "Evil <img src=x onerror=alert(1)>",
                "guidance": "Use \"quotes\" & <tags>",
            }
        ],
    )
    html = export_html(report)
    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert "<img src=x onerror=" not in html
    assert "&lt;img src=x onerror=alert(1)&gt;" in html
    assert "Content-Security-Policy" in html
    assert "script-src 'none'" in html


def test_csv_neutralizes_formula_injection_and_quotes_multiline():
    assert neutralize_csv_cell("=CMD") == "'=CMD"
    assert neutralize_csv_cell("+1+1") == "'+1+1"
    assert neutralize_csv_cell("\t-2") == "'\t-2"
    assert neutralize_csv_cell("@sum") == "'@sum"
    # BOM / zero-width prefixes must not bypass neutralization.
    assert neutralize_csv_cell("\ufeff=CMD").startswith("'")
    assert neutralize_csv_cell("\u200b=1").startswith("'")
    assert neutralize_csv_cell("\u200c+1").startswith("'")
    assert neutralize_csv_cell("\xa0-1").startswith("'")

    report = _minimal_report(
        finding_groups=[
            {
                "group_id": "grp_1",
                "kind": "scan_issue",
                "engine": "legacy",
                "rule_id": "=HYPERLINK(\"http://evil\")",
                "page_key": "demo://x",
                "target_key": "a\nb",
                "member_count": 1,
                "representative_title": "line1\nline2",
            }
        ],
        priorities=[{"group_id": "grp_1", "priority": "P4", "severity": "minor"}],
    )
    csv_text = export_csv_findings(report)
    assert "'=HYPERLINK" in csv_text
    assert "line1\nline2" in csv_text or '"line1\nline2"' in csv_text


def test_json_export_is_bounded_and_sorted():
    payload = export_json(_minimal_report(zzz=1, aaa=2))
    assert payload.startswith(b"{")
    assert len(payload) < MAX_EXPORT_BYTES
    # sort_keys puts aaa before zzz
    assert payload.index(b'"aaa"') < payload.index(b'"zzz"')


def test_oversized_json_export_fails_closed():
    huge = _minimal_report(padding="x" * (MAX_EXPORT_BYTES + 10))
    with pytest.raises(ValueError, match="bounded size"):
        export_json(huge)
