"""Narrow-viewport reflow observations (heuristics, not low-vision simulation)."""
from __future__ import annotations

from playwright.async_api import Page

_OVERFLOW_JS = """(pad) => {
  const doc = document.documentElement;
  const body = document.body;
  const viewport = doc.clientWidth;
  const scroll = Math.max(doc.scrollWidth, body ? body.scrollWidth : 0);
  const overflow = scroll > viewport + pad;
  const offenders = [];
  if (overflow) {
    const all = Array.from(document.querySelectorAll('body *')).slice(0, 400);
    for (const el of all) {
      if (offenders.length >= 8) break;
      const rect = el.getBoundingClientRect();
      const style = getComputedStyle(el);
      if (style.display === 'none' || style.visibility === 'hidden') continue;
      if (rect.width <= viewport + pad) continue;
      let selector = el.tagName.toLowerCase();
      if (el.id && /^[a-zA-Z][\\w-]*$/.test(el.id)) selector += '#' + el.id;
      offenders.push({
        selector: selector.slice(0, 120),
        width: Math.round(rect.width),
        tag: el.tagName.toLowerCase(),
      });
    }
  }
  return {
    document_width: scroll,
    viewport_width: viewport,
    horizontal_overflow: overflow,
    likely_offenders: offenders,
  };
}"""


async def measure_viewport(page: Page, width: int, height: int = 800, pad: int = 8) -> dict:
    await page.set_viewport_size({"width": width, "height": height})
    await page.wait_for_timeout(150)
    data = await page.evaluate(_OVERFLOW_JS, pad)
    data["css_px_width"] = width
    data["css_px_height"] = height
    data["note"] = (
        f"Measured at {width} CSS px. Overflow alone is not a definitive WCAG 1.4.10 "
        "violation; exceptions (e.g. data tables, large graphics) require manual review. "
        "Viewport resizing is not a full low-vision simulation."
    )
    return data


async def assess_reflow(page: Page) -> dict:
    """Retain historical 640px check and add a 320 CSS-px assessment."""
    at_640 = await measure_viewport(page, 640)
    at_320 = await measure_viewport(page, 320)
    # Restore a default desktop viewport for any later evidence captures.
    await page.set_viewport_size({"width": 1280, "height": 800})
    await page.wait_for_timeout(50)
    return {
        "legacy_640": at_640,
        "wcag_reflow_320": at_320,
        # Backward-compatible top-level fields used by Checkpoint 2 consumers.
        "document_width": at_640["document_width"],
        "viewport_width": at_640["viewport_width"],
        "horizontal_overflow": at_640["horizontal_overflow"],
        "limitations": [
            "640px remains the historical Milestone 1 heuristic (~200% zoom at 1280px).",
            "320 CSS px is relevant to WCAG 1.4.10 discussion but is not certification.",
            "Offending element list is bounded and heuristic.",
        ],
    }


def reflow_issues_from_assessment(reflow: dict) -> list[dict]:
    """Create legacy-compatible issue entries for overflow observations."""
    issues = []
    if reflow.get("horizontal_overflow"):
        issues.append({
            "id": "horizontal-overflow",
            "persona": "low_vision",
            "impact": "moderate",
            "title": "Page has horizontal overflow at a narrow viewport",
            "selector": "html",
            "help": (
                "Review layout reflow at 320 CSS px / 400% zoom and verify no "
                "essential content is cut off."
            ),
            "source": "legacy",
            "result_kind": "heuristic",
            "engine": "reflow",
            "wcag": {
                "criteria": ["1.4.10"],
                "levels": ["AA"],
                "versions": ["2.1"],
                "categories": [],
                "other_tags": ["custom-heuristic"],
                "is_best_practice": False,
                "is_wcag_related": True,
                "mapping_note": (
                    "Heuristic signal related to Reflow (1.4.10); overflow alone "
                    "is not a definitive violation."
                ),
            },
        })
    at_320 = reflow.get("wcag_reflow_320") or {}
    if at_320.get("horizontal_overflow"):
        offenders = at_320.get("likely_offenders") or []
        selector = offenders[0]["selector"] if offenders else "html"
        issues.append({
            "id": "reflow-overflow-320",
            "persona": "low_vision",
            "impact": "moderate",
            "title": "Horizontal overflow observed at 320 CSS px viewport",
            "selector": selector,
            "help": (
                "Investigate whether essential content requires two-dimensional "
                "scrolling at 320 CSS px. Confirm exceptions before treating as a "
                "WCAG 1.4.10 failure."
            ),
            "source": "reflow",
            "result_kind": "heuristic",
            "engine": "reflow",
            "evidence_hint": "reflow-320",
            "wcag": {
                "criteria": ["1.4.10"],
                "levels": ["AA"],
                "versions": ["2.1"],
                "categories": [],
                "other_tags": ["custom-heuristic"],
                "is_best_practice": False,
                "is_wcag_related": True,
                "mapping_note": (
                    "Observation at 320 CSS px relevant to 1.4.10; not certification."
                ),
            },
        })
    return issues
