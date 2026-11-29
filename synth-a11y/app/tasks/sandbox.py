"""Offline browser sandbox for fixture task runs (privileged setup/teardown).

This module is a *privileged internal*: it creates the Chromium context, wires
every network-containment layer **before any page exists**, and always closes
what it opened. It is not reachable by a planner, persona or client.

Layers (each independently useful; none is claimed to be a complete boundary):

1. ``context.route("**/*")`` — every request is authorized by the pure Scope
   Guard; only exact approved fixture documents are fulfilled from memory
   (always HTTP 200, never a redirect). Everything else is aborted.
2. ``context.route_web_socket`` — WebSockets are closed and recorded.
3. ``--host-resolver-rules=MAP * ~NOTFOUND`` — Chromium cannot resolve any host
   even if a hop bypasses interception (Playwright does not route redirect
   hops of a fulfilled 3xx; verified empirically for this checkpoint).
   WebRTC can open UDP sockets that neither interception nor the resolver
   rules see (verified: a STUN probe reached a loopback listener), so
   ``--force-webrtc-ip-handling-policy=disable_non_proxied_udp`` is also set.
4. Content-Security-Policy on every fulfilled page (``connect-src 'none'``,
   ``form-action 'none'``, ``frame-src 'none'`` ...).
5. Trusted init script: ``window.open`` is neutralized and native form
   submission is always cancelled (page handlers still run locally).
6. Service workers blocked, downloads refused, extra pages (popups) closed,
   dialogs dismissed.

Residual risks (documented in the README): this relies on Chromium + Playwright
behavior, not an OS sandbox; DNS rebinding/TOCTOU and production egress control
are out of scope because no real network target is ever contacted.
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, field
from typing import AsyncIterator

from playwright.async_api import (
    Browser,
    BrowserContext,
    Download,
    Error as PlaywrightError,
    Page,
    Request,
    Route,
    WebSocketRoute,
    async_playwright,
)

from ..scanner.lifecycle import (
    WEBRTC_CONTAINMENT_ARG,
    close_quietly as _close_quietly,
    create_without_orphaning as _create_without_orphaning,
    finish_despite_cancellation as _finish_despite_cancellation,
    stop_playwright as _stop_playwright,
)
from .fixtures import FixtureSite
from .models import ApprovedScope
from .scope_guard import (
    SCOPE_NETWORK_SIDE_EFFECT,
    SCOPE_PATH_DENIED,
    SCOPE_POPUP_DENIED,
    SCOPE_WEBSOCKET_DENIED,
    authorize_request,
)
from .urls import UrlRejected, canonicalize_url

CHROMIUM_ARGS = (
    "--host-resolver-rules=MAP * ~NOTFOUND",
    WEBRTC_CONTAINMENT_ARG,
    "--disable-background-networking",
    "--disable-component-update",
    "--no-first-run",
)
CONTENT_SECURITY_POLICY = (
    "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
    "img-src 'none'; connect-src 'none'; frame-src 'none'; object-src 'none'; "
    "form-action 'none'; base-uri 'none'; frame-ancestors 'none'"
)
RESPONSE_HEADERS = {
    "Content-Security-Policy": CONTENT_SECURITY_POLICY,
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}
# Trusted implementation JS (constant, never model- or user-supplied).
TRUSTED_INIT_SCRIPT = """
(() => {
  'use strict';
  try {
    Object.defineProperty(window, 'open', {
      value: () => null, writable: false, configurable: false,
    });
  } catch (error) { /* already locked */ }
  window.addEventListener('submit', (event) => {
    event.preventDefault();
  }, true);
})();
"""
MAX_RECORDED_DENIALS = 200
DEFAULT_VIEWPORT = {"width": 1280, "height": 800}


@dataclass
class DenialLog:
    """Append-only, bounded record of containment denials during a run."""

    reasons: list[str] = field(default_factory=list)

    def record(self, reason_code: str) -> None:
        if len(self.reasons) < MAX_RECORDED_DENIALS:
            self.reasons.append(reason_code)

    @property
    def count(self) -> int:
        return len(self.reasons)

    def reasons_since(self, start: int) -> list[str]:
        return self.reasons[start:]


@dataclass(frozen=True)
class SandboxLayers:
    """Layer toggles exist only so tests can prove each layer independently."""

    csp: bool = True
    init_script: bool = True


@dataclass
class Sandbox:
    """Handles owned by the runner. Planners and personas never receive this."""

    context: BrowserContext
    page: Page
    denials: DenialLog
    served_documents: list[str] = field(default_factory=list)


def _is_main_frame_request(request: Request) -> bool:
    try:
        return request.frame.parent_frame is None
    except PlaywrightError:
        return False


def make_request_handler(
    scope: ApprovedScope,
    site: FixtureSite,
    denials: DenialLog,
    served: list[str],
    layers: SandboxLayers,
):
    """Route handler: fulfill exact approved fixture documents, abort the rest."""

    async def handle(route: Route) -> None:
        request = route.request
        decision = authorize_request(
            scope,
            request.url,
            method=request.method,
            resource_type=request.resource_type,
            is_main_frame=_is_main_frame_request(request),
        )
        page = _page_for_allowed_request(site, request.url) if decision.allowed else None
        if page is None:
            denials.record(decision.reason_code if not decision.allowed else SCOPE_PATH_DENIED)
            await route.abort("blockedbyclient")
            return
        served.append(page.path)
        headers = dict(RESPONSE_HEADERS) if layers.csp else {"Cache-Control": "no-store"}
        await route.fulfill(
            status=200,
            content_type="text/html; charset=utf-8",
            headers=headers,
            body=page.html,
        )

    return handle


def _page_for_allowed_request(site: FixtureSite, url: str):
    try:
        return site.page_for_path(canonicalize_url(url).path)
    except UrlRejected:
        return None


def make_websocket_handler(denials: DenialLog):
    async def handle(ws: WebSocketRoute) -> None:
        denials.record(SCOPE_WEBSOCKET_DENIED)
        await ws.close()

    return handle


async def _attach_page_guards(context: BrowserContext, page: Page, denials: DenialLog) -> None:
    async def on_new_page(other: Page) -> None:
        if other is page:
            return
        denials.record(SCOPE_POPUP_DENIED)
        with suppress(PlaywrightError):
            await other.close()

    async def on_dialog(dialog) -> None:
        with suppress(PlaywrightError):
            await dialog.dismiss()

    async def on_download(download: Download) -> None:
        denials.record(SCOPE_NETWORK_SIDE_EFFECT)
        with suppress(PlaywrightError):
            await download.cancel()

    context.on("page", on_new_page)
    page.on("dialog", on_dialog)
    page.on("download", on_download)


async def _create_contained_context(browser: Browser, scope, site, denials, served, layers):
    context = await browser.new_context(
        viewport=dict(DEFAULT_VIEWPORT),
        accept_downloads=False,
        service_workers="block",
        permissions=[],
        locale="en-US",
        ignore_https_errors=False,
    )
    if layers.init_script:
        await context.add_init_script(TRUSTED_INIT_SCRIPT)
    # Containment is installed before any page exists, so no page content can
    # load without passing the guard.
    await context.route("**/*", make_request_handler(scope, site, denials, served, layers))
    await context.route_web_socket("**/*", make_websocket_handler(denials))
    return context


@asynccontextmanager
async def open_sandbox(
    scope: ApprovedScope,
    site: FixtureSite,
    layers: SandboxLayers | None = None,
) -> AsyncIterator[Sandbox]:
    """Launch a contained Chromium page. Always closes everything it opened."""
    layers = layers or SandboxLayers()
    launch_options: dict = {"headless": True, "args": list(CHROMIUM_ARGS)}
    executable = os.getenv("CHROMIUM_EXECUTABLE")
    if executable:
        launch_options["executable_path"] = executable
    playwright = await _create_without_orphaning(async_playwright().start(), _stop_playwright)
    browser: Browser | None = None
    context: BrowserContext | None = None
    try:
        browser = await _create_without_orphaning(
            playwright.chromium.launch(**launch_options), _close_quietly
        )
        denials = DenialLog()
        served: list[str] = []
        context = await _create_contained_context(browser, scope, site, denials, served, layers)
        page = await context.new_page()
        await _attach_page_guards(context, page, denials)
        yield Sandbox(context=context, page=page, denials=denials, served_documents=served)
    finally:
        await _finish_despite_cancellation(_release_everything(context, browser, playwright))


async def _release_everything(context, browser, playwright) -> None:
    await _close_quietly(context)
    await _close_quietly(browser)
    await _stop_playwright(playwright)
