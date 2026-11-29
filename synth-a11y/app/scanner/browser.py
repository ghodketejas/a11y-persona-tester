"""Browser lifecycle and URL safety helpers."""
from __future__ import annotations

import asyncio
import ipaddress
import os
import re
import socket
from collections.abc import Callable, Iterable
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from playwright.async_api import async_playwright, Browser, Page, Error as PlaywrightError

from .fixtures import is_fixture_url, load_fixture_html
from .lifecycle import (
    WEBRTC_CONTAINMENT_ARG,
    close_quietly,
    create_without_orphaning,
    finish_despite_cancellation,
    stop_playwright,
)


class ScanError(Exception):
    pass


_LOCAL_SUFFIXES = (".local", ".internal", ".localhost", ".localdomain", ".lan", ".home.arpa")
_NUMERIC_LABEL = re.compile(r"(?:\d+|0x[0-9a-f]*)", re.IGNORECASE)
_BLOCKED_V6_NETWORKS = (
    ipaddress.ip_network("::/96"),  # deprecated IPv4-compatible
    ipaddress.ip_network("64:ff9b:1::/48"),  # local-use NAT64
    ipaddress.ip_network("2001::/32"),  # Teredo
)
_NAT64_WELL_KNOWN = ipaddress.ip_network("64:ff9b::/96")
DNS_TIMEOUT_SECONDS = 6


def is_public_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """True only for globally routable unicast addresses (embedded IPv4 is unwrapped)."""
    if ip.version == 6:
        if ip.ipv4_mapped is not None:
            return is_public_ip(ip.ipv4_mapped)
        if ip in _NAT64_WELL_KNOWN:
            return is_public_ip(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF))
        if ip.sixtofour is not None:
            return is_public_ip(ip.sixtofour)
        if any(ip in network for network in _BLOCKED_V6_NETWORKS):
            return False
    return ip.is_global and not ip.is_multicast


def _default_resolver(host: str) -> list[str]:
    return [info[4][0] for info in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)]


def validate_public_url(
    url: str,
    resolve_dns: bool = True,
    resolver: Callable[[str], Iterable[str]] | None = None,
) -> str:
    """Reject common SSRF targets. Prototype-grade only — not a public security boundary.

    Residual risk: DNS can change between this check and Chromium's own lookup
    (rebinding). Public hosting would need an egress-restricted sandbox.
    """
    cleaned = url.strip()
    if not cleaned or any(ord(ch) < 33 or ord(ch) == 127 or ch == "\\" for ch in cleaned):
        raise ValueError("Enter a valid public http:// or https:// URL.")
    try:
        parsed = urlsplit(cleaned)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError:
        raise ValueError("Enter a valid public http:// or https:// URL.") from None
    if parsed.scheme not in {"https", "http"} or not hostname or parsed.username or parsed.password:
        raise ValueError("Enter a valid public http:// or https:// URL.")
    if not hostname.isascii():
        raise ValueError("Use the ASCII (punycode) form of the host name.")
    host = hostname.rstrip(".").lower()
    if host in {"localhost", "localhost.localdomain"} or host.endswith(_LOCAL_SUFFIXES):
        raise ValueError("Local/private network websites are blocked in this prototype.")
    if port is not None and port not in {80, 443}:
        raise ValueError("For safety, only port 80 or 443 is allowed.")

    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        if not is_public_ip(literal):
            raise ValueError("Private, loopback and reserved IP addresses cannot be scanned.")
        return cleaned
    if _NUMERIC_LABEL.fullmatch(host.rsplit(".", 1)[-1]):
        # 2130706433, 0x7f.1, 017700000001, 127.1 ... browsers parse these as IPv4.
        raise ValueError("Numeric host forms are not accepted; use a normal host name.")
    if resolve_dns:
        try:
            addresses = list((resolver or _default_resolver)(host))
        except (socket.gaierror, OSError):
            raise ValueError("Website host could not be resolved.") from None
        if not addresses:
            raise ValueError("Website host could not be resolved.")
        for address in addresses:
            try:
                resolved = ipaddress.ip_address(str(address).split("%", 1)[0])
            except ValueError:
                raise ValueError("Website host resolves to a blocked network address.") from None
            if not is_public_ip(resolved):
                raise ValueError("Website host resolves to a blocked network address.")
    return cleaned


async def validate_public_url_async(url: str) -> str:
    """Resolve DNS off the event loop with a hard timeout."""
    try:
        return await asyncio.wait_for(
            asyncio.to_thread(validate_public_url, url), timeout=DNS_TIMEOUT_SECONDS
        )
    except asyncio.TimeoutError:
        raise ValueError("Website host could not be resolved in time.") from None


async def _validate_request(route):
    """Validate every request (including redirect hops and popups) before it leaves.

    Fail-closed: any validation error or timeout aborts the request.
    """
    req_url = route.request.url
    if req_url.startswith(("data:", "blob:", "about:")):
        return await route.continue_()
    try:
        await validate_public_url_async(req_url)
    except ValueError:
        return await route.abort()
    return await route.continue_()


async def _close_websocket(ws):
    """The read-only scanner never needs WebSockets."""
    await ws.close(code=1008, reason="blocked by scanner")


async def _close_popup_quietly(popup: Page) -> None:
    try:
        await popup.close()
    except PlaywrightError:
        pass


_popup_tasks: set[asyncio.Task] = set()


def _close_popup(popup: Page) -> None:
    task = asyncio.ensure_future(_close_popup_quietly(popup))
    _popup_tasks.add(task)
    task.add_done_callback(_popup_tasks.discard)


@asynccontextmanager
async def launch_browser():
    """Launch Chromium and always close it, including on failure or cancellation.

    Creation and teardown are cancellation-safe (see ``lifecycle``): a request
    cancelled while Chromium starts, or while it is being closed, still stops
    the browser and the Playwright driver. A failing ``browser.close()`` can no
    longer skip ``playwright.stop()``.
    """
    executable_path = os.getenv("CHROMIUM_EXECUTABLE") or None
    pw = await create_without_orphaning(async_playwright().start(), stop_playwright)
    browser: Browser | None = None
    try:
        launch_options = {"headless": True, "args": [WEBRTC_CONTAINMENT_ARG]}
        if executable_path:
            launch_options["executable_path"] = executable_path
        browser = await create_without_orphaning(pw.chromium.launch(**launch_options), close_quietly)
        yield browser
    finally:
        await finish_despite_cancellation(_release_browser(browser, pw))


async def _release_browser(browser: Browser | None, pw) -> None:
    await close_quietly(browser)
    await stop_playwright(pw)


async def open_target_page(browser: Browser, url: str) -> Page:
    """Create a context/page and load a fixture or public URL."""
    context = await browser.new_context(
        viewport={"width": 1280, "height": 800},
        accept_downloads=False,
        service_workers="block",
    )
    page = await context.new_page()
    if is_fixture_url(url):
        await page.set_content(load_fixture_html(url), wait_until="domcontentloaded")
    else:
        # Context-level routing also covers popups and any later pages.
        await context.route("**/*", _validate_request)
        await context.route_web_socket("**/*", _close_websocket)
        context.on("page", _close_popup)
        await page.goto(url, wait_until="domcontentloaded", timeout=20000)
        await page.wait_for_timeout(500)
    return page


def playwright_to_scan_error(exc: BaseException) -> ScanError:
    from playwright.async_api import TimeoutError as PlaywrightTimeout

    if isinstance(exc, PlaywrightTimeout):
        return ScanError("The website did not load before the 20-second timeout.")
    if isinstance(exc, PlaywrightError):
        msg = str(exc)
        if "Executable doesn't exist" in msg or "Please run the following" in msg:
            return ScanError("Chromium is not installed. Run: python -m playwright install chromium")
        return ScanError("Browser could not load or test this site. Check the URL and try again.")
    return ScanError(str(exc))
