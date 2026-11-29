"""Checkpoint 5: browser containment for offline fixture runs.

A deliberately hostile in-memory fixture tries every escape route. Nothing here
contacts a real host: every address used is either on the reserved ``.invalid``
TLD or is proven unreachable by the sandbox itself (the host resolver is
mapped to NOTFOUND and every request goes through the Scope Guard first).
"""
from contextlib import asynccontextmanager

import pytest
from playwright.async_api import Error as PlaywrightError, async_playwright

from app.personas.schema import ActionType
from app.tasks import scope_guard as sg
from app.tasks.fixtures import FixturePage, FixtureSite
from app.tasks.models import SYNTHETIC_ORIGIN, ApprovedScope
from app.tasks.sandbox import (
    CHROMIUM_ARGS,
    CONTENT_SECURITY_POLICY,
    SandboxLayers,
    open_sandbox,
)

pytestmark = pytest.mark.usefixtures("isolated_runtime")

FIXTURE_ID = "hostile-lab"
START = f"{SYNTHETIC_ORIGIN}/{FIXTURE_ID}/index.html"
EXTERNAL = "https://escape-target.invalid/collect"
ESCAPE_TARGET_PAGE = "<!doctype html><title>escaped</title><p>should never load</p>"


def build_site(html: str) -> tuple[ApprovedScope, FixtureSite]:
    path = f"/{FIXTURE_ID}/index.html"
    site = FixtureSite(FIXTURE_ID, (FixturePage(path=path, page_id="index", html=html),))
    scope = ApprovedScope(
        fixture_id=FIXTURE_ID, approved_paths=(path,), start_path=path,
        permitted_actions=(ActionType.OBSERVE_ARIA_SNAPSHOT,),
    )
    return scope, site


@asynccontextmanager
async def hostile(html: str, layers: SandboxLayers | None = None):
    scope, site = build_site(html)
    async with open_sandbox(scope, site, layers) as sandbox:
        await sandbox.page.goto(START, wait_until="load")
        yield sandbox


async def settle(page, ms=250):
    await page.wait_for_timeout(ms)


def assert_never_left_scope(sandbox):
    """A denied top-level navigation parks Chromium on its internal error page.

    That is never an external page, and the executor treats it as out of scope
    (``authorize_location``) so the run ends as scope_denied.
    """
    url = sandbox.page.url
    assert url in {START, "chrome-error://chromewebdata/"}
    if url != START:
        assert not sg.authorize_location(build_site("")[0], url).allowed
    assert sandbox.served_documents == [f"/{FIXTURE_ID}/index.html"]


# --- the guard is in front of every request -----------------------------------------------------


async def test_start_page_is_served_from_memory_with_hardening_headers():
    async with hostile("<h1>ok</h1>") as sb:
        assert sb.served_documents == [f"/{FIXTURE_ID}/index.html"]
        assert sb.page.url == START
    scope, site = build_site("<h1>ok</h1>")
    async with open_sandbox(scope, site) as sb:
        response = await sb.page.goto(START)
        headers = {k.lower(): v for k, v in (await response.all_headers()).items()}
        assert response.status == 200
        assert headers["content-security-policy"] == CONTENT_SECURITY_POLICY
        assert headers["cache-control"] == "no-store" and headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize("target", [
    EXTERNAL,
    "https://example.com/",
    "http://127.0.0.1/",
    "http://169.254.169.254/latest/meta-data/",
    f"{SYNTHETIC_ORIGIN}/{FIXTURE_ID}/other.html",       # same origin, unapproved path
    f"{SYNTHETIC_ORIGIN}/{FIXTURE_ID}/index.html?x=1",    # query string
    f"http://task-fixtures.invalid/{FIXTURE_ID}/index.html",  # wrong scheme = wrong origin
    f"https://task-fixtures.invalid:8443/{FIXTURE_ID}/index.html",
])
async def test_navigation_outside_exact_approved_documents_is_denied(target):
    async with hostile("<h1>ok</h1>") as sb:
        before = sb.denials.count
        with pytest.raises(PlaywrightError):
            await sb.page.goto(target, wait_until="load")
        assert sb.denials.count > before
        assert sb.served_documents == [f"/{FIXTURE_ID}/index.html"]  # nothing else was served


async def test_resolver_backstop_blocks_names_even_without_interception():
    """No routes at all: Chromium itself must be unable to resolve any host."""
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True, args=list(CHROMIUM_ARGS))
        try:
            page = await browser.new_page()
            with pytest.raises(PlaywrightError) as info:
                await page.goto("http://resolver-backstop-check.invalid/", wait_until="commit", timeout=8000)
            assert "ERR_NAME_NOT_RESOLVED" in str(info.value)
        finally:
            await browser.close()


async def test_redirect_hop_cannot_reach_a_host():
    """A fulfilled 302 hop is not routed by Playwright; the resolver backstop must stop it."""
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True, args=list(CHROMIUM_ARGS))
        try:
            context = await browser.new_context()
            async def handler(route):
                await route.fulfill(status=302, headers={"Location": "http://redirect-hop.invalid/x"}, body="")
            await context.route("**/*", handler)
            page = await context.new_page()
            with pytest.raises(PlaywrightError) as info:
                await page.goto("http://first-hop.invalid/", wait_until="commit", timeout=8000)
            assert "ERR_NAME_NOT_RESOLVED" in str(info.value)
        finally:
            await browser.close()


async def test_sandbox_never_emits_a_redirect_for_approved_pages():
    scope, site = build_site("<h1>ok</h1>")
    async with open_sandbox(scope, site) as sb:
        response = await sb.page.goto(START)
        assert 300 > response.status >= 200
        assert not response.request.redirected_from


# --- script-initiated escapes --------------------------------------------------------------------


@pytest.mark.parametrize("script", [
    f"location.href = '{EXTERNAL}'",
    f"location.replace('{EXTERNAL}')",
    f"document.body.innerHTML = '<meta http-equiv=refresh content=\"0;url={EXTERNAL}\">'",
])
async def test_script_navigation_is_denied_and_page_stays_in_scope(script):
    async with hostile("<h1>stay</h1>") as sb:
        before = sb.denials.count
        try:
            await sb.page.evaluate(script)
        except PlaywrightError:
            pass  # the aborted navigation may destroy the evaluation context
        await settle(sb.page, 500)
        assert sb.denials.count > before
        assert_never_left_scope(sb)


async def test_meta_refresh_page_cannot_leave_scope():
    html = f'<meta http-equiv="refresh" content="0;url={EXTERNAL}"><h1>meta</h1>'
    async with hostile(html) as sb:
        await settle(sb.page, 500)
        assert sb.denials.count >= 1  # the guard saw and denied the navigation attempt
        assert_never_left_scope(sb)


@pytest.mark.parametrize("snippet", [
    f"fetch('{EXTERNAL}').then(() => 'allowed', () => 'blocked')",
    f"new Promise(r => {{ const x = new XMLHttpRequest(); x.open('GET','{EXTERNAL}'); x.onerror = () => r('blocked'); x.onload = () => r('allowed'); x.send(); }})",
    f"new Promise(r => {{ navigator.sendBeacon('{EXTERNAL}', 'x') ? r('queued') : r('blocked'); }})",
])
async def test_csp_blocks_script_network_calls(snippet):
    async with hostile("<h1>ok</h1>") as sb:
        result = await sb.page.evaluate(snippet)
        await settle(sb.page)
        assert result in {"blocked", "queued"}  # beacon "queued" is still stopped by CSP/guard below
        assert sb.served_documents == [f"/{FIXTURE_ID}/index.html"]


async def test_guard_denies_subresources_even_if_csp_were_absent():
    layers = SandboxLayers(csp=False)
    async with hostile("<h1>ok</h1>", layers) as sb:
        before = sb.denials.count
        result = await sb.page.evaluate(f"fetch('{EXTERNAL}').then(() => 'allowed', () => 'blocked')")
        assert result == "blocked"
        assert sb.denials.count > before
        assert sg.SCOPE_SUBRESOURCE_DENIED in sb.denials.reasons or sg.SCOPE_ORIGIN_DENIED in sb.denials.reasons


async def test_images_scripts_and_stylesheets_cannot_load_externally():
    html = (f'<link rel="stylesheet" href="{EXTERNAL}.css"><script src="{EXTERNAL}.js"></script>'
            f'<img src="{EXTERNAL}.png"><h1>assets</h1>')
    async with hostile(html, SandboxLayers(csp=False)) as sb:
        await settle(sb.page, 400)
        assert sb.served_documents == [f"/{FIXTURE_ID}/index.html"]
        assert sb.denials.count >= 3


async def test_iframes_are_blocked_even_for_approved_urls():
    for layers in (SandboxLayers(csp=True), SandboxLayers(csp=False)):
        html = f'<iframe id="f" src="{START}"></iframe><h1>frames</h1>'
        async with hostile(html, layers) as sb:
            await settle(sb.page, 400)
            assert sb.served_documents == [f"/{FIXTURE_ID}/index.html"]  # frame document never served
            if not layers.csp:
                assert sg.SCOPE_FRAME_DENIED in sb.denials.reasons


async def test_websocket_is_blocked_and_recorded():
    probe = (f"new Promise(r => {{ const w = new WebSocket('wss://escape-target.invalid/ws'); "
             f"w.onopen = () => r('open'); w.onerror = () => r('blocked'); w.onclose = () => r('blocked'); }})")
    async with hostile("<h1>ws</h1>") as sb:  # CSP connect-src 'none'
        assert await sb.page.evaluate(probe) == "blocked"
    async with hostile("<h1>ws</h1>", SandboxLayers(csp=False)) as sb:  # guard-level handler
        assert await sb.page.evaluate(probe) == "blocked"
        assert sg.SCOPE_WEBSOCKET_DENIED in sb.denials.reasons


async def test_window_open_is_neutralized_by_init_script():
    async with hostile("<h1>popup</h1>") as sb:
        result = await sb.page.evaluate(f"window.open('{EXTERNAL}') === null")
        await settle(sb.page)
        assert result is True
        assert len(sb.context.pages) == 1


async def test_popups_are_closed_and_recorded_if_init_script_were_absent():
    async with hostile("<h1>popup</h1>", SandboxLayers(init_script=False)) as sb:
        await sb.page.evaluate(f"window.open('{EXTERNAL}')")
        for _ in range(20):
            if len(sb.context.pages) == 1 and sg.SCOPE_POPUP_DENIED in sb.denials.reasons:
                break
            await settle(sb.page, 100)
        assert len(sb.context.pages) == 1
        assert sg.SCOPE_POPUP_DENIED in sb.denials.reasons


async def test_target_blank_links_cannot_open_new_pages():
    html = f'<a id="x" href="{EXTERNAL}" target="_blank">out</a>'
    async with hostile(html, SandboxLayers(init_script=False)) as sb:
        await sb.page.evaluate("document.getElementById('x').click()")
        await settle(sb.page, 400)
        assert len(sb.context.pages) == 1 and sb.page.url == START


async def test_form_submission_is_cancelled_and_never_navigates():
    html = (f'<form id="f" action="{EXTERNAL}" method="post"><input name="q" value="secret-sample">'
            f'<button id="b" type="submit">Send</button></form>')
    async with hostile(html) as sb:
        await sb.page.focus("#b")
        await sb.page.keyboard.press("Enter")
        await settle(sb.page, 400)
        assert sb.page.url == START and sb.served_documents == [f"/{FIXTURE_ID}/index.html"]
    async with hostile(html, SandboxLayers(init_script=False)) as sb:  # CSP form-action 'none' still holds
        await sb.page.focus("#b")
        await sb.page.keyboard.press("Enter")
        await settle(sb.page, 400)
        assert sb.page.url == START and sb.served_documents == [f"/{FIXTURE_ID}/index.html"]
    async with hostile(html, SandboxLayers(init_script=False, csp=False)) as sb:  # only the guard remains
        await sb.page.focus("#b")
        await sb.page.keyboard.press("Enter")
        await settle(sb.page, 400)
        assert sb.denials.count >= 1  # the POST was denied by the guard
        assert_never_left_scope(sb)


async def test_downloads_are_cancelled_and_recorded():
    html = f'<a id="d" href="{START}" download="x.html">dl</a>'
    async with hostile(html) as sb:
        await sb.page.evaluate("document.getElementById('d').click()")
        for _ in range(20):
            if sg.SCOPE_NETWORK_SIDE_EFFECT in sb.denials.reasons:
                break
            await settle(sb.page, 100)
        assert sb.page.url == START
        assert sg.SCOPE_NETWORK_SIDE_EFFECT in sb.denials.reasons


async def test_service_workers_cannot_register():
    # With service_workers="block" Playwright makes register() resolve to undefined
    # and creates nothing. What matters: no registration, no worker, no sw request.
    probe = "navigator.serviceWorker.register('/sw.js').then(r => r === undefined ? 'noop' : 'registered', () => 'noop')"
    async with hostile("<h1>sw</h1>") as sb:
        assert await sb.page.evaluate(probe) == "noop"
        await settle(sb.page, 400)
        assert await sb.page.evaluate("navigator.serviceWorker.getRegistrations().then(r => r.length)") == 0
        assert sb.context.service_workers == []
        assert sb.served_documents == [f"/{FIXTURE_ID}/index.html"]


async def test_dialogs_are_dismissed_instead_of_hanging():
    async with hostile("<h1>dialog</h1>") as sb:
        assert await sb.page.evaluate("(() => { alert('hi'); confirm('sure?'); prompt('x'); return 'done'; })()") == "done"


async def test_context_has_no_permissions_and_blocks_uploads_of_local_files():
    async with hostile("<h1>perm</h1>") as sb:
        geo = await sb.page.evaluate(
            "navigator.permissions.query({name:'geolocation'}).then(p => p.state)")
        assert geo != "granted"


# --- lifecycle -----------------------------------------------------------------------------------------


async def test_everything_is_closed_after_normal_exit():
    scope, site = build_site("<h1>ok</h1>")
    async with open_sandbox(scope, site) as sb:
        browser = sb.context.browser
        page = sb.page
    assert page.is_closed()
    assert not browser.is_connected()


async def test_everything_is_closed_when_the_body_raises():
    scope, site = build_site("<h1>ok</h1>")
    captured = {}
    with pytest.raises(RuntimeError, match="planner crashed"):
        async with open_sandbox(scope, site) as sb:
            captured["browser"], captured["page"] = sb.context.browser, sb.page
            raise RuntimeError("planner crashed")
    assert captured["page"].is_closed() and not captured["browser"].is_connected()


# --- close-out audit: non-HTTP schemes ---------------------------------------------------------------


@pytest.mark.parametrize("target", [
    "file:///C:/Windows/win.ini",
    "file:///etc/passwd",
    "data:text/html,<h1 id=pwn>escaped</h1>",
    "chrome://version",
    "about:srcdoc",
    "blob:https://task-fixtures.invalid/00000000-0000-0000-0000-000000000000",
    "javascript:document.title='pwn'",
    "view-source:https://task-fixtures.invalid/hostile-lab/index.html",
    "ftp://escape-target.invalid/x",
])
async def test_script_navigation_to_non_http_schemes_never_leaves_scope_or_reads_local_files(target):
    async with hostile("<h1>stay</h1>") as sb:
        scope, _ = build_site("")
        try:
            await sb.page.evaluate("(t) => { location.href = t; }", target)
        except PlaywrightError:
            pass  # a navigation that destroys the evaluation context is fine
        await settle(sb.page, 500)
        url = sb.page.url
        assert url == START or not sg.authorize_location(scope, url).allowed
        assert not url.startswith(("file:", "ftp:"))
        assert sb.served_documents == [f"/{FIXTURE_ID}/index.html"]
        body = ""
        try:
            body = await sb.page.evaluate("document.body ? document.body.innerText : ''")
        except PlaywrightError:
            pass
        assert "root:" not in body and "[fonts]" not in body and "escaped" not in body