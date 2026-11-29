"""Browser lifecycle and URL safety helpers."""
from __future__ import annotations

import asyncio
import ipaddress
import os
import socket
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from playwright.async_api import async_playwright, Browser, Page, Error as PlaywrightError

from .fixtures import is_fixture_url, load_fixture_html


class ScanError(Exception):
    pass


def validate_public_url(url: str, resolve_dns: bool = True) -> str:
    """Reject common SSRF targets. Prototype-grade only — not a public security boundary."""
    parsed = urlsplit(url.strip())
    if parsed.scheme not in {"https", "http"} or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Enter a valid public http:// or https:// URL.")
    host = parsed.hostname.rstrip(".").lower()
    if host in {"localhost", "localhost.localdomain"} or host.endswith((".local", ".internal", ".localhost")):
        raise ValueError("Local/private network websites are blocked in this prototype.")
    if parsed.port and parsed.port not in {80, 443}:
        raise ValueError("For safety, only port 80 or 443 is allowed.")
    try:
        ip = ipaddress.ip_address(host)
        if not ip.is_global:
            raise ValueError("Private, loopback and reserved IP addresses cannot be scanned.")
    except ValueError as exc:
        if "cannot be scanned" in str(exc):
            raise
        if resolve_dns:
            try:
                addresses = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
            except socket.gaierror:
                raise ValueError("Website host could not be resolved.") from None
            if not addresses:
                raise ValueError("Website host could not be resolved.")
            for addr in addresses:
                if not ipaddress.ip_address(addr[4][0]).is_global:
                    raise ValueError("Website host resolves to a blocked network address.")
    return url.strip()


async def _validate_request(route):
    """Block obvious unsafe subresources/redirects; public hosting needs stronger isolation."""
    req_url = route.request.url
    if req_url.startswith(("data:", "blob:", "about:")):
        return await route.continue_()
    try:
        await asyncio.wait_for(asyncio.to_thread(validate_public_url, req_url), timeout=4)
    except (ValueError, asyncio.TimeoutError):
        return await route.abort()
    return await route.continue_()


@asynccontextmanager
async def launch_browser():
    """Launch Chromium and always close it, including on failure."""
    executable_path = os.getenv("CHROMIUM_EXECUTABLE") or None
    pw = await async_playwright().start()
    browser: Browser | None = None
    try:
        launch_options = {"headless": True}
        if executable_path:
            launch_options["executable_path"] = executable_path
        browser = await pw.chromium.launch(**launch_options)
        yield browser
    finally:
        if browser is not None:
            await browser.close()
        await pw.stop()


async def open_target_page(browser: Browser, url: str) -> Page:
    """Create a context/page and load a fixture or public URL."""
    context = await browser.new_context(
        viewport={"width": 1280, "height": 800},
        accept_downloads=False,
    )
    page = await context.new_page()
    if is_fixture_url(url):
        await page.set_content(load_fixture_html(url), wait_until="domcontentloaded")
    else:
        await page.route("**/*", _validate_request)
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
