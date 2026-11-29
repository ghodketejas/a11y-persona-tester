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


async def _blur_active(page: Page) -> None:
    await page.evaluate("document.activeElement && document.activeElement.blur()")


async def _collect_tab_path(
    page: Page, key: str, limit: int = 60
) -> tuple[list[dict], bool, str | None]:
    """Return (samples, cycle_detected, error_message)."""
    samples: list[dict] = []
    seen: set[tuple] = set()
    cycle_detected = False
    try:
        await _blur_active(page)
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
    except PlaywrightError as exc:
        return samples, cycle_detected, f"{key} traversal failed: {exc}"
    return samples, cycle_detected, None


async def _tab_until_match(page: Page, match_js: str, limit: int = 40) -> tuple[bool, str | None]:
    """Tab from a blurred start until match_js is truthy. No programmatic focus."""
    try:
        await _blur_active(page)
        for _ in range(limit):
            await page.keyboard.press("Tab")
            if await page.evaluate(match_js):
                return True, None
        return False, None
    except PlaywrightError as exc:
        return False, f"Tab match probe failed: {exc}"


async def _fixture_activation(page: Page, url: str) -> dict:
    """Keyboard activation only on controlled fixtures (never external sites).

    Does not modify the target control's DOM and does not call element.focus()
    on the activation target. Focus is reached only via Tab when possible.
    """
    result = {
        "attempted": False,
        "status": "not_applicable",
        "message": "Activation probes run only on controlled offline fixtures.",
        "before_state": None,
        "after_state": None,
        "method": "keyboard-tab-then-enter",
        "dom_mutated": False,
        "programmatic_focus_on_target": False,
    }
    if not is_fixture_url(url):
        return result

    result["attempted"] = True
    try:
        if url == DEMO_ACCESSIBLE:
            before = await page.evaluate(
                "() => document.getElementById('activation-status')?.dataset?.state || null"
            )
            reached, tab_error = await _tab_until_match(
                page,
                "() => document.activeElement && document.activeElement.id === 'add-to-cart'",
            )
            if tab_error:
                result["status"] = "error"
                result["message"] = tab_error
                result["before_state"] = before
                return result
            if not reached:
                result["status"] = "not_observed"
                result["message"] = (
                    "Add to cart was not reached by Tab during the bounded probe; "
                    "Enter was not sent to the target."
                )
                result["before_state"] = before
                return result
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
                    "Tab reached Add to cart and Enter changed activation-status. "
                    "This is reachability/activation evidence, not full task success."
                )
            else:
                result["status"] = "not_observed"
                result["message"] = (
                    "Tab reached Add to cart but Enter did not change the fixture "
                    "activation state."
                )
            return result

        if url == DEMO_INACCESSIBLE:
            before = await page.evaluate(
                "() => document.getElementById('fake-btn')?.textContent || null"
            )
            # Natural Tab only — do not alter tabindex or focus the mouse-only control.
            reached = False
            tab_error = None
            try:
                await _blur_active(page)
                for _ in range(40):
                    await page.keyboard.press("Tab")
                    focused = await page.evaluate(
                        "() => document.activeElement && document.activeElement.id === 'fake-btn'"
                    )
                    if focused:
                        reached = True
                        break
                await page.keyboard.press("Enter")
            except PlaywrightError as exc:
                tab_error = str(exc)

            after = await page.evaluate(
                "() => document.getElementById('fake-btn')?.textContent || null"
            )
            result["before_state"] = before
            result["after_state"] = after
            if tab_error:
                result["status"] = "error"
                result["message"] = f"Activation probe failed: {tab_error}"
                return result
            if not reached and before == after:
                result["status"] = "not_keyboard_operable"
                result["message"] = (
                    "Fixture Add to cart control was not reached via Tab and Enter "
                    "did not change it (mouse-only div). Confirmed barrier on this "
                    "controlled page — not a claim about external sites. Probe did "
                    "not modify the target DOM or programmatically focus it."
                )
            elif before != after:
                result["status"] = "activated"
                result["message"] = "Unexpected keyboard activation of the mouse-only control."
            else:
                result["status"] = "not_observed"
                result["message"] = "Keyboard activation outcome was inconclusive."
            return result

        result["status"] = "not_applicable"
        result["message"] = f"No activation script for fixture {url}."
        return result
    except PlaywrightError as exc:
        result["status"] = "error"
        result["message"] = f"Activation probe failed: {exc}"
    return result


def _probe_status_from_parts(*errors: str | None, activation: dict | None = None) -> tuple[str, list[str]]:
    """Failed probes must never report ok."""
    collected = [e for e in errors if e]
    if activation and activation.get("status") == "error":
        collected.append(str(activation.get("message") or "activation error"))
    if collected:
        return "error", collected
    return "ok", []


async def keyboard_probe(page: Page, task_target: str, url: str = "") -> dict:
    """Forward/reverse Tab probe with optional target reachability and fixture activation."""
    forward, forward_cycle, forward_error = await _collect_tab_path(page, "Tab")
    reverse, reverse_cycle, reverse_error = await _collect_tab_path(page, "Shift+Tab")

    target_status = "not_requested"
    target_message = "No target label provided. Add one to test keyboard reachability."
    if task_target:
        if forward_error:
            target_status = "error"
            target_message = (
                "Keyboard reachability could not be evaluated because Tab traversal failed."
            )
        else:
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
    probe_status, probe_errors = _probe_status_from_parts(
        forward_error, reverse_error, activation=activation
    )

    return {
        "probe_status": probe_status,
        "probe_errors": probe_errors,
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
            "Fixture activation uses Tab/Enter only; it does not mutate target DOM "
            "or programmatically focus the activation target.",
        ],
    }
