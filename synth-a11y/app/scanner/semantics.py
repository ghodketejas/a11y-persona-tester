"""Bounded semantic / accessibility-tree observations via Playwright APIs.

Uses Playwright 1.65+ `aria_snapshot` (YAML-like role/name tree). This is
computed accessibility data from Chromium via Playwright — not a real screen
reader and not disability simulation. DOM approximations are labeled separately.
"""
from __future__ import annotations

from playwright.async_api import Page, Error as PlaywrightError

_MAX_SNAPSHOT_CHARS = 6000
_MAX_NAMED_CONTROLS = 25


async def capture_semantics(page: Page) -> dict:
    snapshot = None
    snapshot_error = None
    try:
        # Playwright Page.locator(...).aria_snapshot() returns a string.
        snapshot = await page.locator("body").aria_snapshot()
        if isinstance(snapshot, str) and len(snapshot) > _MAX_SNAPSHOT_CHARS:
            snapshot = snapshot[:_MAX_SNAPSHOT_CHARS] + "\n… [truncated]"
    except (PlaywrightError, AttributeError) as exc:
        snapshot_error = str(exc)

    named_controls = []
    try:
        named_controls = await page.evaluate(
            """(limit) => {
              const nodes = Array.from(document.querySelectorAll(
                'a[href],button,input,select,textarea,[role="button"],[role="link"]'
              )).slice(0, limit);
              return nodes.map(el => {
                const domApprox = (
                  el.getAttribute('aria-label') ||
                  (el.labels && el.labels[0] ? el.labels[0].textContent : '') ||
                  el.getAttribute('alt') ||
                  (el.innerText || '').trim() ||
                  el.getAttribute('title') ||
                  ''
                ).trim().slice(0, 120);
                return {
                  tag: el.tagName.toLowerCase(),
                  id: el.id || '',
                  role_attr: el.getAttribute('role') || '',
                  dom_name_approximation: domApprox,
                  name_provenance: 'dom-approximation',
                };
              });
            }""",
            _MAX_NAMED_CONTROLS,
        )
    except PlaywrightError:
        named_controls = []

    return {
        "api": "playwright.locator.aria_snapshot",
        "playwright_note": (
            "Verified against Playwright 1.65.x which exposes aria_snapshot. "
            "Older page.accessibility.snapshot APIs are not used."
        ),
        "aria_snapshot": snapshot,
        "aria_snapshot_status": "ok" if snapshot is not None else "error",
        "aria_snapshot_error": snapshot_error,
        "named_controls_sample": named_controls,
        "limitations": [
            "Not a real screen-reader session.",
            "Does not simulate disability or assistive-technology user behavior.",
            "DOM name approximations are distinct from computed accessibility data.",
            "Browser-specific Chromium AX tree details may differ from other engines.",
        ],
    }
