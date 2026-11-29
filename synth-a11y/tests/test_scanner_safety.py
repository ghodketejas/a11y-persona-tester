"""Legacy scanner URL safety (mocked DNS only) and Checkpoint 4 enforcement fixes.

No real DNS lookups and no network: resolvers are injected or monkeypatched,
and browser objects are fakes. Private/metadata addresses are only ever
*named* here to prove they are refused; nothing contacts them.
"""
import asyncio

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.main import app
from app.personas import policy
from app.personas.library import get_persona
from app.personas.schema import ActionType, AllowedKey, CapabilitySet, ProposedAction
from app.scanner import ScanError, browser as scanner_browser, scan_site
from app.scanner.browser import (
    _validate_request,
    is_public_ip,
    open_target_page,
    validate_public_url,
    validate_public_url_async,
)

pytestmark = pytest.mark.usefixtures("isolated_runtime")

client = TestClient(app)
PUBLIC_RESOLVER = lambda host: ["93.184.216.34"]  # noqa: E731 - documentation address style


def blocked(url, **kwargs):
    with pytest.raises(ValueError):
        validate_public_url(url, **kwargs)


# --- literal and syntactic rejection (no DNS needed) --------------------------------------------------


@pytest.mark.parametrize("url", [
    "http://example.com:0/",
    "http://example.com:00/",
    "http://example.com:abc/",
    "http://example.com:65536/",
    "http://example.com:8080/",
    "https://example.com:22/",
    "http://2130706433/",          # decimal 127.0.0.1
    "http://0x7f000001/",          # hex
    "http://0x7f.1/",              # mixed hex dotted
    "http://017700000001/",        # octal
    "http://127.1/",               # short form
    "http://0/",
    "http://[::ffff:127.0.0.1]/",  # IPv4-mapped loopback
    "http://[::ffff:7f00:1]/",
    "http://[::ffff:10.0.0.1]/",
    "http://[64:ff9b::7f00:1]/",   # NAT64 embedding loopback
    "http://[64:ff9b::a00:1]/",    # NAT64 embedding 10.0.0.1
    "http://[2002:7f00:1::1]/",    # 6to4 embedding loopback
    "http://[2001:0:4136:e378:8000:63bf:3fff:fdd2]/",  # Teredo
    "http://[::1]/", "http://[::]/", "http://[fe80::1]/", "http://[fc00::1]/",
    "http://224.0.0.1/",           # multicast
    "http://169.254.169.254/latest/meta-data/",
    "http://100.64.0.1/", "http://192.168.0.10/", "http://172.16.5.5/", "http://198.18.0.1/", "http://240.0.0.1/",
    "http://localhost/", "http://LOCALHOST./", "http://printer.local/", "http://db.internal/",
    "http://nas.lan/", "http://router.home.arpa/", "http://host.localdomain/", "http://a.localhost/",
    "https://user:pass@example.com/", "https://user@example.com/",
    "ftp://example.com/", "file:///etc/passwd", "javascript:alert(1)", "data:text/html,x", "gopher://example.com/",
    "", "   ", "http://", "https:///path", "//example.com", "example.com",
    "http://exam ple.com/", "http://example.com/\tpath", "http://example.com/\npath",
    "http://example.com\\@127.0.0.1/", "http://example.com/\x00", "http://example.com/\x7f",
    "http://exämple.com/", "http://ｅxample.com/",
])
def test_unsafe_or_ambiguous_urls_are_refused_without_dns(url):
    blocked(url, resolve_dns=False)


@pytest.mark.parametrize("url", [
    "https://example.com/path?q=1#frag",
    "http://example.com:80/",
    "https://example.com:443/",
    "http://8.8.8.8/",
    "http://[2606:4700::1111]/",
    "http://[64:ff9b::808:808]/",   # NAT64 embedding a public address
    "https://sub.domain.example.org/a/b",
])
def test_ordinary_public_urls_are_accepted_without_dns(url):
    assert validate_public_url(url, resolve_dns=False) == url


def test_public_ip_classification_handles_embedded_and_special_ranges():
    import ipaddress as ip
    for bad in ("::ffff:127.0.0.1", "64:ff9b::7f00:1", "2002:7f00:1::1", "224.0.0.1", "0.0.0.0", "::", "100.64.0.1"):
        assert not is_public_ip(ip.ip_address(bad)), bad
    for good in ("8.8.8.8", "2606:4700::1111", "64:ff9b::808:808", "::ffff:8.8.8.8"):
        assert is_public_ip(ip.ip_address(good)), good


# --- DNS answers (injected resolver, never real) --------------------------------------------------------


def test_public_resolution_is_accepted():
    assert validate_public_url("https://example.com/", resolver=PUBLIC_RESOLVER)


@pytest.mark.parametrize("answers", [
    ["10.0.0.5"],
    ["127.0.0.1"],
    ["169.254.169.254"],
    ["93.184.216.34", "10.0.0.5"],           # mixed public + private must fail
    ["10.0.0.5", "93.184.216.34"],
    ["::1"],
    ["::ffff:127.0.0.1"],
    ["64:ff9b::7f00:1"],
    ["fe80::1%eth0"],                         # scoped address
    ["not-an-ip"],
    ["2130706433"],
])
def test_private_mixed_or_odd_dns_answers_are_refused(answers):
    with pytest.raises(ValueError, match="blocked network address"):
        validate_public_url("https://rebind.example/", resolver=lambda host: answers)


@pytest.mark.parametrize("failure", [
    lambda host: [],
    lambda host: (_ for _ in ()).throw(__import__("socket").gaierror("no such host")),
    lambda host: (_ for _ in ()).throw(OSError("network down")),
])
def test_failed_or_empty_resolution_fails_closed(failure):
    with pytest.raises(ValueError, match="could not be resolved"):
        validate_public_url("https://nowhere.example/", resolver=failure)


def test_resolver_is_not_consulted_for_literals_or_obviously_blocked_hosts():
    def explode(host):
        raise AssertionError("resolver must not be called")

    assert validate_public_url("http://8.8.8.8/", resolver=explode)
    for url in ("http://127.0.0.1/", "http://localhost/", "http://2130706433/", "http://printer.local/"):
        blocked(url, resolver=explode)


async def test_dns_runs_off_the_event_loop_with_a_hard_timeout(monkeypatch):
    import time
    monkeypatch.setattr(scanner_browser, "DNS_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(scanner_browser, "_default_resolver", lambda host: (time.sleep(0.4), ["93.184.216.34"])[1])
    started = time.monotonic()
    with pytest.raises(ValueError, match="in time"):
        await validate_public_url_async("https://slow.example/")
    assert time.monotonic() - started < 0.3  # the loop was never blocked for the full 0.4 s


async def test_event_loop_stays_responsive_during_slow_dns(monkeypatch):
    import time
    monkeypatch.setattr(scanner_browser, "_default_resolver", lambda host: (time.sleep(0.3), ["93.184.216.34"])[1])
    ticks = []

    async def ticker():
        for _ in range(5):
            ticks.append(time.monotonic())
            await asyncio.sleep(0.05)

    await asyncio.gather(validate_public_url_async("https://slow.example/"), ticker())
    assert len(ticks) == 5 and max(b - a for a, b in zip(ticks, ticks[1:])) < 0.2


async def test_scan_site_refuses_unsafe_urls_before_launching_a_browser(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("browser must not launch for a refused URL")

    monkeypatch.setattr("app.scanner.launch_browser", forbidden)
    for url in ("http://127.0.0.1/", "http://[::ffff:127.0.0.1]/", "http://2130706433/", "http://example.com:0/"):
        with pytest.raises(ScanError):
            await scan_site(url)


def test_scan_api_refuses_unsafe_urls():
    for url in ("http://127.0.0.1/", "http://[::1]/", "http://0x7f.1/", "http://example.com:0/"):
        response = client.post("/api/scans", json={"url": url, "task_target": "", "use_ai": False})
        assert response.status_code in {400, 422}
        assert "Traceback" not in response.text


# --- request interception (redirect hops, timeouts) --------------------------------------------------------


class FakeRequest:
    def __init__(self, url, redirected_from=None):
        self.url, self.redirected_from = url, redirected_from


class FakeRoute:
    def __init__(self, url, redirected_from=None):
        self.request = FakeRequest(url, redirected_from)
        self.actions = []

    async def abort(self, *args):
        self.actions.append("abort")

    async def continue_(self, *args):
        self.actions.append("continue")


def resolving(monkeypatch, table):
    monkeypatch.setattr(scanner_browser, "_default_resolver", lambda host: table[host])


async def test_request_handler_allows_public_and_aborts_private(monkeypatch):
    resolving(monkeypatch, {"example.com": ["93.184.216.34"], "intranet.example": ["10.1.2.3"]})
    ok, private, literal = FakeRoute("https://example.com/a"), FakeRoute("https://intranet.example/"), FakeRoute("http://169.254.169.254/")
    for route in (ok, private, literal):
        await _validate_request(route)
    assert (ok.actions, private.actions, literal.actions) == (["continue"], ["abort"], ["abort"])


async def test_every_redirect_hop_is_validated_independently(monkeypatch):
    resolving(monkeypatch, {"example.com": ["93.184.216.34"]})
    first = FakeRoute("https://example.com/start")
    hop = FakeRoute("http://127.0.0.1:8000/admin", redirected_from=first.request)
    await _validate_request(first)
    await _validate_request(hop)
    assert first.actions == ["continue"] and hop.actions == ["abort"]


async def test_request_handler_fails_closed_on_dns_error_and_timeout(monkeypatch):
    import socket
    import time

    def boom(host):
        raise socket.gaierror("nope")

    monkeypatch.setattr(scanner_browser, "_default_resolver", boom)
    failed = FakeRoute("https://unresolvable.example/")
    await _validate_request(failed)
    monkeypatch.setattr(scanner_browser, "DNS_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(scanner_browser, "_default_resolver", lambda host: (time.sleep(0.3), ["93.184.216.34"])[1])
    slow = FakeRoute("https://slow.example/")
    await _validate_request(slow)
    assert failed.actions == ["abort"] and slow.actions == ["abort"]


async def test_data_blob_and_about_urls_are_not_network_requests():
    for url in ("data:text/plain,hi", "blob:https://example.com/abc", "about:blank"):
        route = FakeRoute(url)
        await _validate_request(route)
        assert route.actions == ["continue"]


# --- browser context configuration ----------------------------------------------------------------------------


class FakePage:
    async def goto(self, *args, **kwargs):
        return None

    async def wait_for_timeout(self, ms):
        return None

    async def set_content(self, *args, **kwargs):
        return None


class FakeContext:
    def __init__(self):
        self.routes, self.websockets, self.listeners = [], [], []

    async def new_page(self):
        return FakePage()

    async def route(self, pattern, handler):
        self.routes.append((pattern, handler))

    async def route_web_socket(self, pattern, handler):
        self.websockets.append((pattern, handler))

    def on(self, event, handler):
        self.listeners.append(event)


class FakeBrowser:
    def __init__(self):
        self.context = FakeContext()
        self.kwargs = None

    async def new_context(self, **kwargs):
        self.kwargs = kwargs
        return self.context


async def test_public_page_context_blocks_workers_downloads_popups_and_websockets():
    fake = FakeBrowser()
    await open_target_page(fake, "https://example.com/")
    assert fake.kwargs["service_workers"] == "block" and fake.kwargs["accept_downloads"] is False
    assert [p for p, _ in fake.context.routes] == ["**/*"]  # context-level: also covers popups
    assert [p for p, _ in fake.context.websockets] == ["**/*"]
    assert "page" in fake.context.listeners


async def test_fixture_pages_install_no_network_routes():
    fake = FakeBrowser()
    await open_target_page(fake, "demo://accessible")
    assert fake.context.routes == [] and fake.kwargs["service_workers"] == "block"


# --- Checkpoint 4 enforcement fixes -----------------------------------------------------------------------------


KEYBOARD = get_persona("keyboard")
LOW_VISION = get_persona("low_vision")


def test_explicitly_supplied_irrelevant_parameters_are_denied_even_when_default_valued():
    plain = policy.evaluate_action(KEYBOARD, ProposedAction(action=ActionType.OBSERVE_FOCUS_STATE))
    assert plain.allowed
    for extra in ({"text": ""}, {"scroll_delta_y": 0}, {"zoom_percent": None, "viewport_width": 320}):
        decision = policy.evaluate_action(
            KEYBOARD, ProposedAction(action=ActionType.OBSERVE_FOCUS_STATE, **extra))
        assert not decision.allowed and decision.reason_code == policy.REASON_INVALID_PARAMETERS, extra
    keyed = ProposedAction(action=ActionType.KEY_PRESS, key=AllowedKey.TAB)
    assert policy.evaluate_action(KEYBOARD, keyed).allowed
    keyed_with_text = ProposedAction(action=ActionType.KEY_PRESS, key=AllowedKey.TAB, text="")
    assert policy.evaluate_action(KEYBOARD, keyed_with_text).reason_code == policy.REASON_INVALID_PARAMETERS


def test_policy_http_endpoint_applies_the_same_explicit_parameter_rule():
    ok = client.post("/api/policy/evaluate", json={"persona_id": "keyboard", "action": "observe_focus_state"})
    assert ok.status_code == 200 and ok.json()["allowed"] is True
    for extra in ({"text": ""}, {"scroll_delta_y": 0}):
        response = client.post("/api/policy/evaluate",
                               json={"persona_id": "keyboard", "action": "observe_focus_state", **extra})
        # Rejected at request validation (422) or denied by the evaluator: never allowed.
        assert response.status_code == 422 or response.json()["allowed"] is False, extra


def test_proposed_actions_are_immutable_and_strict():
    action = ProposedAction(action=ActionType.KEY_PRESS, key=AllowedKey.TAB)
    with pytest.raises(ValidationError):
        action.key = AllowedKey.ENTER
    with pytest.raises(ValidationError):
        ProposedAction(action=ActionType.KEY_PRESS, key=AllowedKey.TAB, surprise=1)
    with pytest.raises(ValidationError):
        ProposedAction(action="key_press", key=AllowedKey.TAB)


def test_semantic_flag_and_semantic_actions_must_agree():
    non_semantic = frozenset({ActionType.KEY_PRESS})
    with pytest.raises(ValidationError):
        CapabilitySet(allowed_actions=non_semantic, allowed_keys=frozenset({AllowedKey.TAB}),
                      semantic_observation=True)
    with pytest.raises(ValidationError):
        CapabilitySet(allowed_actions=frozenset({ActionType.OBSERVE_ARIA_SNAPSHOT}), semantic_observation=False)
    assert CapabilitySet(allowed_actions=non_semantic, allowed_keys=frozenset({AllowedKey.TAB}),
                         semantic_observation=False)


def test_semantic_observation_denied_when_profile_forbids_it():
    from app.personas.library import create_custom_persona
    from app.personas.schema import BaseProfileId, CustomPersonaRequest
    custom = create_custom_persona(CustomPersonaRequest(base_profile_id=BaseProfileId.KEYBOARD, display_name="Forged"))
    forged = custom.capabilities.model_copy(update={"semantic_observation": False})  # bypasses validation
    profile = custom.model_copy(update={"capabilities": forged})
    decision = policy.evaluate_action(profile, ProposedAction(action=ActionType.OBSERVE_ARIA_SNAPSHOT))
    assert not decision.allowed and decision.reason_code == policy.REASON_SEMANTIC_FORBIDDEN
    # A forged *built-in* is refused even earlier, by the built-in integrity check.
    builtin = KEYBOARD.model_copy(update={"capabilities": KEYBOARD.capabilities.model_copy(
        update={"semantic_observation": False})})
    assert not policy.evaluate_action(builtin, ProposedAction(action=ActionType.OBSERVE_ARIA_SNAPSHOT)).allowed


@pytest.mark.parametrize("update", [
    {"max_text_entry_length": 5000},
    {"pointer_permitted": True},
    {"allowed_keys": frozenset({AllowedKey.TAB})},  # any divergence from the reviewed set
])
def test_builtin_profile_integrity_is_enforced(update):
    forged = KEYBOARD.capabilities.model_copy(update=update)
    tampered = KEYBOARD.model_copy(update={"capabilities": forged})
    with pytest.raises(ValueError):
        policy.validate_profile_invariants(tampered)
    policy.validate_profile_invariants(KEYBOARD)  # the real built-ins still pass
    policy.validate_profile_invariants(LOW_VISION)
