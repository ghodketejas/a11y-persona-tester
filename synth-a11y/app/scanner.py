"""Browser-based accessibility checks for the first capstone milestone.

This is deliberately a read-only, local-developer prototype. It NEVER clicks or
submits external forms. Restrict input to websites you have permission to test.
"""
import asyncio
import ipaddress
import os
import socket
from urllib.parse import urlsplit

from playwright.async_api import async_playwright, Error as PlaywrightError, TimeoutError as PlaywrightTimeout

from .audit_script import AUDIT_JS
from .personas import PERSONAS

DEMO_URL = "demo://inaccessible"
DEMO_HTML = """<!doctype html><html><head><title>Demo shop – intentionally inaccessible</title>
<style>body{font-family:Arial;margin:35px;max-width:1100px;color:#222}nav a{margin-right:18px}
.cards{display:flex;width:1000px;gap:20px}.box{background:#fafafa;padding:14px;width:400px}
#fake-btn{background:#194a80;color:white;padding:9px;width:130px;cursor:pointer}
</style></head><body>
<h1>Welcome to Demo Shop</h1><nav><a href="#items">Browse items</a><a href="#contact">Contact us</a></nav>
<h3 id="items">Popular products</h3><div class="cards"><div class="box"><img src="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='100' height='60'%3E%3Crect width='100' height='60' fill='%23999'/%3E%3C/svg%3E"><p>Example keyboard</p></div></div>
<h2 id="contact">Contact us</h2><form><input type="text" id="full-name" placeholder="Full name"><input type="email" id="email" placeholder="Email address"><button type="button">Send message</button></form>
<div id="fake-btn" onclick="document.getElementById('fake-btn').textContent='Added!'">Add to cart</div>
</body></html>"""


class ScanError(Exception):
    pass


def validate_public_url(url: str, resolve_dns: bool = True) -> str:
    """Reject common SSRF targets. Do not treat this as a security boundary for a public service."""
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


async def keyboard_probe(page, task_target: str) -> dict:
    """Observed focus traversal; optional task is a target-label reachability probe."""
    focus_samples = []
    seen = set()
    try:
        await page.evaluate("document.activeElement && document.activeElement.blur()")
        for _ in range(60):
            await page.keyboard.press("Tab")
            item = await page.evaluate("""() => {
              let el=document.activeElement;
              if(!el || el===document.body || el===document.documentElement) return null;
              const label=(el.getAttribute('aria-label')||el.innerText||el.value||el.getAttribute('title')||'').trim().slice(0,100);
              return {tag:el.tagName.toLowerCase(),label,html:(el.outerHTML||'').slice(0,120)};
            }""")
            if not item:
                break
            signature = (item["html"], item["label"])
            if signature in seen:
                break
            seen.add(signature)
            focus_samples.append({"tag": item["tag"], "label": item["label"]})
    except PlaywrightError:
        pass
    target_status = "not_requested"
    target_message = "No target label provided. Add one to test keyboard reachability."
    if task_target:
        candidate = next((x for x in focus_samples if task_target.lower() in x["label"].lower()), None)
        if candidate:
            target_status = "reachable"
            target_message = f'Found keyboard-focusable element labeled "{candidate["label"]}".'
        else:
            # A target may exist lower on a page; this does not prove it is impossible to reach.
            target_status = "not_observed"
            target_message = "Target was not reached during the first 60 distinct Tab stops. Manual testing is required."
    return {
        "observed_focus_stops": len(focus_samples),
        "focus_path_sample": focus_samples[:20],
        "task_target": task_target,
        "task_status": target_status,
        "task_message": target_message,
    }


async def scan_site(url: str, task_target: str = "") -> dict:
    if url != DEMO_URL:
        try:
            validate_public_url(url)
        except ValueError as e:
            raise ScanError(str(e)) from e

    executable_path = os.getenv("CHROMIUM_EXECUTABLE") or None
    try:
        async with async_playwright() as pw:
            launch_options = {"headless": True}
            if executable_path:
                launch_options["executable_path"] = executable_path
            browser = await pw.chromium.launch(**launch_options)
            try:
                context = await browser.new_context(viewport={"width": 1280, "height": 800}, accept_downloads=False)
                page = await context.new_page()
                if url == DEMO_URL:
                    await page.set_content(DEMO_HTML, wait_until="domcontentloaded")
                else:
                    await page.route("**/*", _validate_request)
                    await page.goto(url, wait_until="domcontentloaded", timeout=20000)
                    await page.wait_for_timeout(500)
                findings = await page.evaluate(AUDIT_JS)
                keyboard = await keyboard_probe(page, task_target)
                await page.set_viewport_size({"width": 640, "height": 800})
                await page.wait_for_timeout(150)
                # At 640 CSS px: limited approximation of 200% zoom at 1280 CSS px.
                reflow = await page.evaluate("""() => ({
                    document_width:document.documentElement.scrollWidth,
                    viewport_width:document.documentElement.clientWidth,
                    horizontal_overflow:document.documentElement.scrollWidth > document.documentElement.clientWidth+8
                })""")
                issues = findings["issues"]
                if reflow["horizontal_overflow"]:
                    issues.append({
                        "id": "horizontal-overflow", "persona": "low_vision", "impact": "moderate",
                        "title": "Page has horizontal overflow at a narrow viewport",
                        "selector": "html", "help": "Review layout reflow at 320 CSS px / 400% zoom and verify no essential content is cut off.",
                    })
                # Only checks are automated. No simulated 'persona task success' is claimed.
                return {
                    "url": url,
                    "page_title": findings["page_title"],
                    "page_lang": findings["page_lang"],
                    "summary": {
                        "total_issues": len(issues),
                        "serious": sum(x["impact"] == "serious" for x in issues),
                        "moderate": sum(x["impact"] == "moderate" for x in issues),
                        "minor": sum(x["impact"] == "minor" for x in issues),
                        "headings": findings["heading_count"],
                        "interactive_elements": findings["interactive_count"],
                    },
                    "issues": issues,
                    "personas": PERSONAS,
                    "keyboard": keyboard,
                    "reflow": reflow,
                    "ai_summary": None,
                    "ai_status": "not_requested",
                    "disclaimer": "Limited automated heuristics: not WCAG certification or a substitute for tests with real assistive-technology users.",
                }
            finally:
                await browser.close()
    except PlaywrightTimeout as e:
        raise ScanError("The website did not load before the 20-second timeout.") from e
    except PlaywrightError as e:
        msg = str(e)
        if "Executable doesn't exist" in msg or "Please run the following" in msg:
            raise ScanError("Chromium is not installed. Run: python -m playwright install chromium") from e
        raise ScanError("Browser could not load or test this site. Check the URL and try again.") from e
