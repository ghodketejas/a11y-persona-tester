"""Legacy DOM heuristic audit (Checkpoint 1/2). Kept for regression baselines."""
from __future__ import annotations

from playwright.async_api import Page

from ..audit_script import AUDIT_JS


def tag_legacy_issues(issues: list[dict]) -> list[dict]:
    """Add source provenance without changing legacy finding identity."""
    tagged = []
    for issue in issues:
        item = dict(issue)
        item.setdefault("source", "legacy")
        item.setdefault("result_kind", "heuristic")
        item.setdefault("engine", "legacy-dom")
        item.setdefault("wcag", {
            "criteria": [],
            "levels": [],
            "versions": [],
            "categories": [],
            "other_tags": ["custom-heuristic"],
            "is_best_practice": False,
            "is_wcag_related": False,
            "mapping_note": (
                "Legacy DOM heuristic — not an axe rule and not a WCAG "
                "conformance claim. Overlaps with axe findings are counted "
                "separately by source."
            ),
        })
        tagged.append(item)
    return tagged


async def run_legacy_audit(page: Page) -> dict:
    """Execute the original AUDIT_JS and return findings + page metadata."""
    findings = await page.evaluate(AUDIT_JS)
    issues = tag_legacy_issues(list(findings.get("issues") or []))
    return {
        "issues": issues,
        "heading_count": findings.get("heading_count", 0),
        "interactive_count": findings.get("interactive_count", 0),
        "page_title": findings.get("page_title", "(untitled)"),
        "page_lang": findings.get("page_lang", "(missing)"),
        "meta": {
            "engine": "legacy-dom",
            "status": "ok",
            "issue_count": len(issues),
            "note": "Custom heuristics retained for Checkpoint 2 baseline regression.",
        },
    }
