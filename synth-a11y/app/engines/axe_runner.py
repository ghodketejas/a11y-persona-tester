"""Run vendored axe-core inside a Playwright page (offline, no CDN)."""
from __future__ import annotations

import json
from pathlib import Path

from playwright.async_api import Page, Error as PlaywrightError

from .wcag import map_axe_tags_to_wcag, supported_wcag_tag_sets

VENDOR_DIR = Path(__file__).resolve().parent.parent / "vendor" / "axe-core"
AXE_JS_PATH = VENDOR_DIR / "axe.min.js"
AXE_PACKAGE_PATH = VENDOR_DIR / "package.json"
AXE_VERSION = "4.14.1"
AXE_SHA256 = "29348999450CDF2849A8E70B7912FC2DA85A849DA39C0D0D5394F51D4A9ED95C"

# Cap nodes/findings so reports stay bounded.
_MAX_VIOLATIONS = 80
_MAX_INCOMPLETE = 40
_MAX_NODES_PER_RULE = 8


def load_axe_source() -> str:
    """Load the pinned local axe.min.js; raise if missing or empty."""
    if not AXE_JS_PATH.is_file():
        raise FileNotFoundError(
            f"Vendored axe-core not found at {AXE_JS_PATH}. "
            "Restore app/vendor/axe-core/axe.min.js from the official package."
        )
    source = AXE_JS_PATH.read_text(encoding="utf-8")
    if "axe" not in source.lower() or len(source) < 1000:
        raise ValueError("Vendored axe.min.js looks invalid or truncated.")
    return source


def read_vendored_version() -> str:
    """Return version from local package.json when present."""
    if AXE_PACKAGE_PATH.is_file():
        try:
            data = json.loads(AXE_PACKAGE_PATH.read_text(encoding="utf-8"))
            return str(data.get("version") or AXE_VERSION)
        except (OSError, json.JSONDecodeError, TypeError):
            return AXE_VERSION
    return AXE_VERSION


def _selector_from_node(node: dict) -> str:
    targets = node.get("target") or []
    if isinstance(targets, list) and targets:
        first = targets[0]
        if isinstance(first, list):
            return " ".join(str(x) for x in first)[:300]
        return str(first)[:300]
    return "unknown"


def _impact_or_default(value: str | None, default: str = "moderate") -> str:
    allowed = {"critical", "serious", "moderate", "minor"}
    if value in allowed:
        # Map axe "critical" into our serious bucket for MVP severity filters.
        return "serious" if value == "critical" else value
    return default


def _normalize_rule(rule: dict, result_kind: str) -> dict:
    tags = list(rule.get("tags") or [])
    wcag = map_axe_tags_to_wcag(tags)
    nodes = []
    for node in (rule.get("nodes") or [])[:_MAX_NODES_PER_RULE]:
        nodes.append({
            "selector": _selector_from_node(node),
            "html": str(node.get("html") or "")[:240],
            "failure_summary": str(node.get("failureSummary") or "")[:500],
            "any_checks": len(node.get("any") or []),
            "all_checks": len(node.get("all") or []),
            "none_checks": len(node.get("none") or []),
        })
    primary = nodes[0] if nodes else {"selector": "unknown", "html": "", "failure_summary": ""}
    finding_id = f"axe:{rule.get('id', 'unknown')}"
    return {
        "id": finding_id,
        "rule_id": rule.get("id"),
        "source": "axe",
        "result_kind": result_kind,
        "persona": "screen_reader" if "cat.structure" in tags or "cat.text-alternatives" in tags
        else ("keyboard" if "cat.keyboard" in tags else "screen_reader"),
        "impact": _impact_or_default(rule.get("impact")),
        "title": str(rule.get("help") or rule.get("description") or rule.get("id")),
        "description": str(rule.get("description") or "")[:500],
        "help": str(rule.get("help") or "")[:500],
        "help_url": str(rule.get("helpUrl") or "")[:400],
        "selector": primary["selector"],
        "tags": tags,
        "wcag": wcag,
        "nodes": nodes,
        "engine": "axe-core",
        "engine_version": read_vendored_version(),
    }


async def run_axe_audit(page: Page) -> dict:
    """Inject vendored axe and run it on the loaded page.

    Failures are returned as status=error/skipped — never as empty passes.
    """
    version = read_vendored_version()
    meta = {
        "engine": "axe-core",
        "version": version,
        "license": "MPL-2.0",
        "source": "vendored",
        "path": "app/vendor/axe-core/axe.min.js",
        "sha256": AXE_SHA256,
        "supported_wcag_tag_sets": supported_wcag_tag_sets(),
        "status": "ok",
        "error": None,
        "violation_count": 0,
        "incomplete_count": 0,
        "passes_count": 0,
        "inapplicable_count": 0,
    }
    try:
        source = load_axe_source()
    except (OSError, ValueError) as exc:
        meta["status"] = "error"
        meta["error"] = str(exc)
        return {"meta": meta, "violations": [], "incomplete": []}

    try:
        await page.evaluate(source)
        raw = await page.evaluate(
            """async () => {
              if (typeof axe === 'undefined' || !axe.run) {
                return {error: 'axe global missing after script inject'};
              }
              const results = await axe.run(document, {
                resultTypes: ['violations', 'incomplete', 'passes', 'inapplicable'],
              });
              return {
                testEngine: results.testEngine || null,
                violations: results.violations || [],
                incomplete: results.incomplete || [],
                passes: (results.passes || []).length,
                inapplicable: (results.inapplicable || []).length,
              };
            }"""
        )
    except PlaywrightError as exc:
        meta["status"] = "error"
        meta["error"] = f"axe execution failed: {exc}"
        return {"meta": meta, "violations": [], "incomplete": []}

    if not isinstance(raw, dict):
        meta["status"] = "error"
        meta["error"] = "axe returned a non-object result"
        return {"meta": meta, "violations": [], "incomplete": []}

    if raw.get("error"):
        meta["status"] = "error"
        meta["error"] = str(raw["error"])
        return {"meta": meta, "violations": [], "incomplete": []}

    engine_info = raw.get("testEngine") or {}
    if isinstance(engine_info, dict) and engine_info.get("version"):
        meta["runtime_version"] = str(engine_info["version"])

    violations = [
        _normalize_rule(rule, "violation")
        for rule in (raw.get("violations") or [])[:_MAX_VIOLATIONS]
    ]
    incomplete = [
        _normalize_rule(rule, "incomplete")
        for rule in (raw.get("incomplete") or [])[:_MAX_INCOMPLETE]
    ]
    meta["violation_count"] = len(violations)
    meta["incomplete_count"] = len(incomplete)
    meta["passes_count"] = int(raw.get("passes") or 0)
    meta["inapplicable_count"] = int(raw.get("inapplicable") or 0)
    return {"meta": meta, "violations": violations, "incomplete": incomplete}
