"""Cancellation-safe Playwright lifecycle helpers shared by scans and task runs.

A cancelled request must never leave a Playwright driver or Chromium process
running. Two hazards are handled here:

* cancellation that lands while a resource is still being *created* (the
  creation continues in the background and the new resource would be orphaned);
* cancellation that lands inside a ``finally`` block, which would abort the
  remaining close calls.

``create_without_orphaning`` and ``finish_despite_cancellation`` make both
cases release everything and only then propagate the cancellation.
"""
from __future__ import annotations

import asyncio
from contextlib import suppress
from typing import Awaitable, Callable, TypeVar

from playwright.async_api import Error as PlaywrightError

T = TypeVar("T")

# Chromium flags that apply to anything this app launches.
# Page scripts can open UDP sockets through WebRTC, which neither request
# routing nor the resolver rules see; this policy disables non-proxied UDP.
WEBRTC_CONTAINMENT_ARG = "--force-webrtc-ip-handling-policy=disable_non_proxied_udp"


async def create_without_orphaning(
    creation: Awaitable[T], release: Callable[[T], Awaitable[None]]
) -> T:
    """Await a resource-creating coroutine so cancellation can never orphan it.

    If the caller is cancelled mid-creation (for example while the Playwright
    driver or Chromium is still starting), the creation is allowed to finish
    and the new resource is released before the cancellation propagates.
    """
    task = asyncio.ensure_future(creation)
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        with suppress(Exception, asyncio.CancelledError):
            await release(await task)
        raise


async def finish_despite_cancellation(cleanup: Awaitable[None]) -> None:
    """Run teardown to completion even if the caller is cancelled while it runs.

    The teardown runs as its own task; any cancellation is re-raised only after
    it has finished.
    """
    task = asyncio.ensure_future(cleanup)
    cancelled = False
    while not task.done():
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            cancelled = True
        except Exception:
            break
    if task.done() and not task.cancelled():
        task.exception()  # mark retrieved; teardown errors must not mask the real outcome
    if cancelled:
        raise asyncio.CancelledError


async def stop_playwright(playwright) -> None:
    with suppress(Exception):
        await playwright.stop()


async def close_quietly(resource) -> None:
    if resource is None:
        return
    with suppress(PlaywrightError, Exception):
        await resource.close()
