"""Browser actuator: the only code that performs actions/observations for a run.

``TaskExecutor`` is the sole caller. Every method uses a fixed, trusted
implementation (no model/user-supplied script, selector or JS) and a hard
per-operation timeout. Keyboard interaction uses real key events; there is no
``click()``, ``focus()``, ``fill()``, selector shortcut or DOM mutation here.
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Awaitable, TypeVar

from playwright.async_api import Page

from ..personas.schema import AllowedKey
from .models import MAX_OBSERVATION_CHARS
from .scope_guard import ActivationFacts

T = TypeVar("T")

_PLAYWRIGHT_KEYS = {
    AllowedKey.TAB: "Tab",
    AllowedKey.SHIFT_TAB: "Shift+Tab",
    AllowedKey.ENTER: "Enter",
    AllowedKey.SPACE: "Space",
    AllowedKey.ESCAPE: "Escape",
    AllowedKey.ARROW_UP: "ArrowUp",
    AllowedKey.ARROW_DOWN: "ArrowDown",
    AllowedKey.ARROW_LEFT: "ArrowLeft",
    AllowedKey.ARROW_RIGHT: "ArrowRight",
    AllowedKey.HOME: "Home",
    AllowedKey.END: "End",
}
_VIEWPORT_HEIGHT = 800
SETTLE_BEFORE_MS = 100
SETTLE_AFTER_MS = 50

# Trusted read-only observation scripts (constants). They return role/name/state
# only: no raw HTML, no element ids, no hidden answers. ``element_index`` (document
# position) identifies the focused element for trusted verification; the executor
# never passes it to a planner.
ELEMENT_INDEX_JS = "Array.prototype.indexOf.call(document.getElementsByTagName('*'), el)"

_FOCUS_STATE_JS = """() => {
  const el = document.activeElement;
  if (!el || el === document.body || el === document.documentElement) {
    return { is_body: true };
  }
  const tag = el.tagName.toLowerCase();
  const type = (el.getAttribute('type') || '').toLowerCase();
  let name = el.getAttribute('aria-label') || '';
  if (!name && el.labels && el.labels.length) {
    name = el.labels[0].innerText || el.labels[0].textContent || '';
  }
  if (!name) {
    const buttonLike = tag === 'input' && ['button', 'submit', 'reset'].includes(type);
    name = buttonLike ? (el.value || '') : (el.innerText || el.getAttribute('title') || '');
  }
  return {
    is_body: false,
    tag: tag,
    role: el.getAttribute('role') || '',
    input_type: type,
    name: name.trim().replace(/\\s+/g, ' ').slice(0, 120),
    disabled: !!el.disabled,
    element_index: """ + ELEMENT_INDEX_JS + """,
  };
}"""

_ACTIVATION_FACTS_JS = """() => {
  const el = document.activeElement;
  if (!el || el === document.body || el === document.documentElement) {
    return { tag: 'body' };
  }
  const form = el.form || (el.closest ? el.closest('form') : null);
  return {
    tag: el.tagName.toLowerCase(),
    role: el.getAttribute('role') || '',
    input_type: (el.getAttribute('type') || '').toLowerCase(),
    href: (el.tagName === 'A' && el.hasAttribute('href')) ? el.href : null,
    target: el.getAttribute('target') || '',
    has_download: el.hasAttribute('download'),
    disabled: !!el.disabled,
    read_only: !!el.readOnly,
    in_form: !!form,
    form_action_attr: form ? form.getAttribute('action') : null,
    form_method: form ? (form.method || 'get') : 'get',
    form_target: form ? (form.getAttribute('target') || '') : '',
    submit_override_attr: el.hasAttribute('formaction')
      || el.hasAttribute('formmethod') || el.hasAttribute('formtarget'),
    element_index: """ + ELEMENT_INDEX_JS + """,
  };
}"""


class PageGateway:
    """Narrow, timeout-bounded access to one contained page."""

    def __init__(self, page: Page, timeout_seconds: float) -> None:
        self._page = page
        self._timeout = timeout_seconds

    async def _bounded(self, awaitable: Awaitable[T]) -> T:
        return await asyncio.wait_for(awaitable, timeout=self._timeout)

    def current_url(self) -> str:
        return self._page.url

    async def press_key(self, key: AllowedKey) -> None:
        await self._bounded(self._page.keyboard.press(_PLAYWRIGHT_KEYS[key]))

    async def type_text(self, text: str) -> None:
        await self._bounded(self._page.keyboard.type(text))

    async def set_viewport_width(self, width: int) -> None:
        size = {"width": width, "height": _VIEWPORT_HEIGHT}
        await self._bounded(self._page.set_viewport_size(size))

    async def read_aria_snapshot(self) -> str:
        snapshot = await self._bounded(self._page.locator("body").aria_snapshot())
        return snapshot[:MAX_OBSERVATION_CHARS]

    async def read_focus_state(self) -> dict:
        state = await self._bounded(self._page.evaluate(_FOCUS_STATE_JS))
        return state if isinstance(state, dict) else {"is_body": True}

    async def read_activation_facts(self) -> ActivationFacts:
        raw = await self._bounded(self._page.evaluate(_ACTIVATION_FACTS_JS))
        return _facts_from_raw(raw if isinstance(raw, dict) else {})

    async def capture_screenshot(self, path: Path) -> int:
        await self._bounded(self._page.screenshot(path=str(path), type="png"))
        return path.stat().st_size

    async def settle_after_interaction(self) -> None:
        """Let a possible navigation start and finish, within the op budget."""
        await self._bounded(self._page.wait_for_timeout(SETTLE_BEFORE_MS))
        await self._bounded(self._page.wait_for_load_state("load"))
        await self._bounded(self._page.wait_for_timeout(SETTLE_AFTER_MS))


def _facts_from_raw(raw: dict) -> ActivationFacts:
    return ActivationFacts(
        tag=str(raw.get("tag") or ""),
        role=str(raw.get("role") or ""),
        input_type=str(raw.get("input_type") or ""),
        href=raw.get("href") if isinstance(raw.get("href"), str) else None,
        target=str(raw.get("target") or ""),
        has_download=bool(raw.get("has_download")),
        disabled=bool(raw.get("disabled")),
        read_only=bool(raw.get("read_only")),
        in_form=bool(raw.get("in_form")),
        form_action_attr=(
            raw.get("form_action_attr") if isinstance(raw.get("form_action_attr"), str) else None
        ),
        form_method=str(raw.get("form_method") or "get"),
        form_target=str(raw.get("form_target") or ""),
        submit_override_attr=bool(raw.get("submit_override_attr")),
        element_index=bounded_element_index(raw.get("element_index")),
    )


def bounded_element_index(value: object) -> int | None:
    """A document position, or None for anything that is not a plausible one."""
    if type(value) is int and 0 <= value < 1_000_000:
        return value
    return None
