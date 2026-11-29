"""Safe machine- and human-readable report exports."""
from __future__ import annotations

import csv
import html
import io
import json
import re
from typing import Any

from .contracts import MAX_EXPORT_BYTES

# Leading whitespace, BOM, and zero-width / format chars that spreadsheets may
# ignore before treating a cell as a formula.
_FORMULA_PREFIX = re.compile(
    r"^[\s\t\r\n\ufeff\u200b\u200c\u200d\u2060\xa0]*[=+\-@]"
)


def neutralize_csv_cell(value: Any) -> str:
    text = "" if value is None else str(value)
    if _FORMULA_PREFIX.match(text):
        return "'" + text
    return text


def export_json(report: dict[str, Any]) -> bytes:
    payload = json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False).encode("utf-8")
    if len(payload) > MAX_EXPORT_BYTES:
        raise ValueError("JSON export exceeds the bounded size limit")
    return payload


def export_csv_findings(report: dict[str, Any]) -> str:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, quoting=csv.QUOTE_MINIMAL, lineterminator="\n")
    writer.writerow(
        [
            "group_id",
            "priority",
            "kind",
            "engine",
            "rule_id",
            "page_key",
            "target_key",
            "member_count",
            "title",
            "severity",
        ]
    )
    priorities = {
        item["group_id"]: item
        for item in report.get("priorities", [])
        if isinstance(item, dict) and item.get("group_id")
    }
    for group in report.get("finding_groups", []):
        if not isinstance(group, dict):
            continue
        priority = priorities.get(group.get("group_id"), {})
        writer.writerow(
            [
                neutralize_csv_cell(group.get("group_id")),
                neutralize_csv_cell(priority.get("priority")),
                neutralize_csv_cell(group.get("kind")),
                neutralize_csv_cell(group.get("engine")),
                neutralize_csv_cell(group.get("rule_id")),
                neutralize_csv_cell(group.get("page_key")),
                neutralize_csv_cell(group.get("target_key")),
                neutralize_csv_cell(group.get("member_count")),
                neutralize_csv_cell(group.get("representative_title")),
                neutralize_csv_cell(priority.get("severity")),
            ]
        )
    text = buffer.getvalue()
    if len(text.encode("utf-8")) > MAX_EXPORT_BYTES:
        raise ValueError("CSV export exceeds the bounded size limit")
    return text


def _li(text: str) -> str:
    return f"<li>{html.escape(text)}</li>"


def export_html(report: dict[str, Any]) -> str:
    meta = report.get("provenance", {})
    metrics = report.get("metrics", {})
    completion = metrics.get("completion", {})
    parts = [
        "<!DOCTYPE html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        '<meta http-equiv="Content-Security-Policy" '
        "content=\"default-src 'none'; style-src 'unsafe-inline'; img-src 'none'; "
        "script-src 'none'; base-uri 'none'; form-action 'none';\">",
        f"<title>{html.escape('Synth A11y results report')}</title>",
        "<style>body{font-family:Segoe UI,sans-serif;margin:1.5rem;line-height:1.45}"
        "table{border-collapse:collapse;width:100%;margin:1rem 0}"
        "th,td{border:1px solid #444;padding:.4rem .5rem;text-align:left;vertical-align:top}"
        "h1,h2{margin-top:1.4rem}.muted{color:#444;font-size:.95rem}</style>",
        "</head><body>",
        "<h1>Synth A11y results report</h1>",
        f"<p class=\"muted\">Schema {html.escape(str(report.get('schema_version')))} · "
        f"generation {html.escape(str(report.get('generation_version')))} · "
        f"app {html.escape(str(report.get('app_version')))}</p>",
        f"<p>Created {html.escape(str(report.get('created_at') or ''))}</p>",
        "<h2>Selection</h2><ul>",
    ]
    selection = report.get("selection", {})
    scan_ids = selection.get("loaded_scan_ids") or []
    run_ids = selection.get("loaded_task_run_ids") or []
    parts.append(_li("scans loaded: " + (", ".join(scan_ids) if scan_ids else "(none)")))
    parts.append(_li("task runs loaded: " + (", ".join(run_ids) if run_ids else "(none)")))
    for omission in selection.get("omissions") or []:
        parts.append(
            _li(
                f"omission {omission.get('kind')}:{omission.get('record_id')} "
                f"({omission.get('reason')})"
            )
        )
    parts.append("</ul>")

    parts.append("<h2>Task completion</h2>")
    if completion.get("available"):
        parts.append(
            "<p>"
            + html.escape(
                f"{completion.get('name')}: {completion.get('numerator')}/"
                f"{completion.get('denominator')} = {completion.get('value')}"
            )
            + "</p>"
        )
    else:
        parts.append("<p>task_completion_rate: not available (empty denominator)</p>")
    parts.append("<ul>")
    for status, count in sorted((metrics.get("outcome_counts") or {}).items()):
        parts.append(_li(f"{status}: {count}"))
    parts.append("</ul>")

    parts.append("<h2>Finding groups</h2><table><thead><tr>")
    for header in (
        "Priority", "Group", "Engine", "Rule", "Members", "Title"
    ):
        parts.append(f"<th>{html.escape(header)}</th>")
    parts.append("</tr></thead><tbody>")
    priority_map = {
        item.get("group_id"): item
        for item in report.get("priorities") or []
        if isinstance(item, dict)
    }
    for group in report.get("finding_groups") or []:
        if not isinstance(group, dict):
            continue
        priority = priority_map.get(group.get("group_id"), {})
        cells = [
            priority.get("priority"),
            group.get("group_id"),
            group.get("engine"),
            group.get("rule_id"),
            group.get("member_count"),
            group.get("representative_title"),
        ]
        parts.append("<tr>" + "".join(f"<td>{html.escape(str(c or ''))}</td>" for c in cells) + "</tr>")
        explanation = priority.get("explanation")
        if explanation:
            parts.append(
                "<tr><td colspan=\"6\" class=\"muted\">"
                + html.escape(str(explanation))
                + "</td></tr>"
            )
    parts.append("</tbody></table>")

    parts.append("<h2>Recommendations</h2><ul>")
    for rec in report.get("recommendations") or []:
        if not isinstance(rec, dict):
            continue
        parts.append(
            _li(
                f"{rec.get('recommendation_id')}: {rec.get('title')} — {rec.get('guidance')}"
            )
        )
    parts.append("</ul>")

    parts.append("<h2>Limitations</h2><ul>")
    for line in report.get("limitations") or []:
        parts.append(_li(str(line)))
    parts.append("</ul>")
    parts.append(
        "<p class=\"muted\">Evidence is referenced by local API paths only; "
        "screenshot bytes and filesystem paths are not inlined.</p>"
    )
    parts.append("</body></html>")
    text = "".join(parts)
    if len(text.encode("utf-8")) > MAX_EXPORT_BYTES:
        raise ValueError("HTML export exceeds the bounded size limit")
    return text


EXPORT_MEDIA_TYPES = {
    "json": "application/json; charset=utf-8",
    "html": "text/html; charset=utf-8",
    "csv": "text/csv; charset=utf-8",
}

EXPORT_FILENAMES = {
    "json": "synth-a11y-report.json",
    "html": "synth-a11y-report.html",
    "csv": "synth-a11y-report.csv",
}
