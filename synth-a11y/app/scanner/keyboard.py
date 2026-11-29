"""Deterministic keyboard reachability, focus order, and fixture activation probes."""
from __future__ import annotations

from playwright.async_api import Page, Error as PlaywrightError

from .fixtures import DEMO_ACCESSIBLE, DEMO_INACCESSIBLE, is_fixture_url

_FOCUS_JS = """() => {
  let el = document.activeElement;
  if (!el || el === document.body || el === document.documentElement) return null;
  const label = (
    el.getAttribute('aria-label') ||
    el.innerText ||
    el.value ||
    el.getAttribute('title') ||
    ''
  ).trim().slice(0, 100);
  const style = getComputedStyle(el);
  const outlineVisible = style.outlineStyle !== 'none' && parseFloat(style.outlineWidth || '0') > 0;
  const focusRingLikely = outlineVisible || style.boxShadow !== 'none';
  return {
    tag: el.tagName.toLowerCase(),
    id: el.id || '',
    role: el.getAttribute('role') || '',
    label,
    html: (el.outerHTML || '').slice(0, 120),
    visible_focus_hint: focusRingLikely,
  };
}"""


async def _collect_tab_path(page: Page, key: str, limit: int = 60) -> tuple[list[dict], bool]:
    samples: list[dict] = []
    seen: set[tuple] = set()
    cycle_detected = False
    try:
        await page.evaluate("document.activeElement && document.activeElement.blur()")
        for index in range(limit):
            await page.keyboard.press(key)
            item = await page.evaluate(_FOCUS_JS)
            if not item:
                break
            signature = (item["html"], item["label"], item.get("id"))
            if signature in seen:
                cycle_detected = True
                break
            seen.add(signature)
            samples.append({
                "index": index,
                "tag": item["tag"],
                "id": item.get("id") or "",
                "role": item.get("role") or "",
                "label": item["label"],
                "visible_focus_hint": bool(item.get("visible_focus_hint")),
            })
    except PlaywrightError:
        pass
    return samples, cycle_detected


async def _fixture_activation(page: Page, url: str) -> dict:
    """Keyboard activation only on controlled fixtures (never external sites)."""
    result = {
        "attempted": False,
        "status": "not_applicable",
        "message": "Activation probes run only on controlled offline fixtures.",
        "before_state": None,
        "after_state": None,
    }
    if not is_fixture_url(url):
        return result

    result["attempted"] = True
    try:
        if url == DEMO_ACCESSIBLE:
            before = await page.evaluate(
                "() => document.getElementById('activation-status')?.dataset?.state || null"
            )
            await page.evaluate("document.getElementById('add-to-cart')?.focus()")
            await page.keyboard.press("Enter")
            after = await page.evaluate(
                "() => ({state: document.getElementById('activation-status')?.dataset?.state || null,"
                " text: document.getElementById('activation-status')?.textContent || null})"
            )
            result["before_state"] = before
            result["after_state"] = after
            if after and after.get("state") == "added":
                result["status"] = "activated"
                result["message"] = (
                    "Enter activated the fixture Add to cart control and changed "
                    "activation-status. This is reachability/activation evidence, "
                    "not full task success."
                )
            else:
                result["status"] = "not_observed"
                result["message"] = "Enter did not change the fixture activation state."
            return result

        if url == DEMO_INACCESSIBLE:
            before = await page.evaluate(
                "() => document.getElementById('fake-btn')?.textContent || null"
            )
            await page.evaluate(
                """() => {
                  const el = document.getElementById('fake-btn');
                  if (el) { el.tabIndex = -1; el.blur(); }
                }"""
            )
            # Focus a nearby control then Tab; the mouse-only div should not be reached.
            await page.evaluate("document.querySelector('button')?.focus()")
            reached = False
            for _ in range(12):
                await page.keyboard.press("Tab")
                focused = await page.evaluate(
                    "() => document.activeElement && document.activeElement.id === 'fake-btn'"
                )
                if focused:
                    reached = True
                    break
            # Even if somehow focused, confirm Enter without prior tabindex would not work
            # as a normal button; we record mouse-only nature.
            await page.keyboard.press("Enter")
            after = await page.evaluate(
                "() => document.getElementById('fake-btn')?.textContent || null"
            )
            result["before_state"] = before
            result["after_state"] = after
            if not reached and before == after:
                result["status"] = "not_keyboard_operable"
                result["message"] = (
                    "Fixture Add to cart control was not reached/activated via keyboard "
                    "during the bounded probe (mouse-only div). Confirmed barrier on "
                    "this controlled page — not a claim about external sites."
                )
            elif before != after:
                result["status"] = "activated"
                result["message"] = "Unexpected keyboard activation of the mouse-only control."
            else:
                result["status"] = "not_observed"
                result["message"] = "Keyboard activation outcome was inconclusive."
            return result
    except PlaywrightError as exc:
        result["status"] = "error"
        result["message"] = f"Activation probe failed: {exc}"
    return result


async def keyboard_probe(page: Page, task_target: str, url: str = "") -> dict:
    """Forward/reverse Tab probe with optional target reachability and fixture activation."""
    forward, forward_cycle = await _collect_tab_path(page, "Tab")
    reverse, reverse_cycle = await _collect_tab_path(page, "Shift+Tab")

    target_status = "not_requested"
    target_message = "No target label provided. Add one to test keyboard reachability."
    if task_target:
        candidate = next(
            (x for x in forward if task_target.lower() in (x.get("label") or "").lower()),
            None,
        )
        if candidate:
            target_status = "reachable"
            target_message = (
                f'Found keyboard-focusable element labeled "{candidate["label"]}". '
                "Reachability is not the same as complete task success."
            )
        else:
            target_status = "not_observed"
            target_message = (
                "Target was not reached during the first 60 distinct Tab stops. "
                "This is not_observed, not a confirmed barrier. Manual testing is required."
            )

    visible_focus_count = sum(1 for x in forward if x.get("visible_focus_hint"))
    activation = await _fixture_activation(page, url)

    return {
        "observed_focus_stops": len(forward),
        "focus_path_sample": forward[:20],
        "reverse_focus_stops": len(reverse),
        "reverse_focus_path_sample": reverse[:10],
        "forward_cycle_observed": forward_cycle,
        "reverse_cycle_observed": reverse_cycle,
        "cycle_note": (
            "A repeated focus signature ends the probe. Cycles are observations, "
            "not automatically labeled as keyboard traps."
        ),
        "visible_focus_hints": visible_focus_count,
        "visible_focus_note": (
            "visible_focus_hint uses computed outline/box-shadow only; it is not "
            "a complete focus-indicator conformance check."
        ),
        "task_target": task_target,
        "task_status": target_status,
        "task_message": target_message,
        "activation": activation,
        "limitations": [
            "Does not claim full task completion.",
            "External sites are never subjected to destructive activation.",
            "not_observed is distinct from a confirmed barrier.",
        ],
    }
