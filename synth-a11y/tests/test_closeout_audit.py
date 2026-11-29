"""Checkpoint 5 close-out audit: regression tests for defects found by auditing.

Each test here guards a defect that was reproduced before it was fixed:

* ``is_safe_id`` accepted a trailing newline (``$`` matches before ``\\n``).
* A planner could claim ``blocked_by`` and obtain ``policy_denied`` / ``scope_denied``
  with no matching denial in the executor trace.
* ``TaskRunRecord`` accepted traces/counts/evidence that disagreed with each other.
* WebRTC let page script send UDP to an arbitrary address (bypassing request routing).
* The legacy browser lifecycle could leak the Playwright driver on cancellation or when
  ``browser.close()`` failed.

The last group audits what a Checkpoint 6 planner can reach.
"""
import ast
import asyncio
import gc
import json
import socket
import sqlite3
import threading
from enum import Enum
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from playwright.async_api import Browser, BrowserContext, Error as PlaywrightError, Page

from app import main
from app.main import app
from app.personas.schema import ActionType, AllowedKey
from app.scanner import browser as scanner_browser
from app.scanner.browser import launch_browser
from app.scanner.evidence import is_safe_id
from app.tasks import planners, runner, storage
from app.tasks.actuator import PageGateway
from app.tasks.catalog import get_task
from app.tasks.executor import TaskExecutor
from app.tasks.fixtures import FixtureSite, get_fixture_site
from app.tasks.models import TaskRunRecord, TerminalStatus
from app.tasks.planners import PlannerHandle, PlannerReport, StopReason
from app.tasks.runner import run_task
from app.tasks.sandbox import Sandbox, open_sandbox
from app.tasks.verifier import TrustedProbe

pytestmark = pytest.mark.usefixtures("isolated_runtime")
client = TestClient(app)


# --- identifier validation ---------------------------------------------------------------------------


@pytest.mark.parametrize("value", ["abc\n", "abc\r\n", "\nabc", "a b", "a/b", "..", "a.png", "", "x" * 65, "ab\x00"])
def test_is_safe_id_rejects_newlines_and_traversal(value):
    assert is_safe_id(value) is False


@pytest.mark.parametrize("value", ["abc", "shot-3", "A_b-9", "a" * 64])
def test_is_safe_id_accepts_plain_ids(value):
    assert is_safe_id(value) is True


def test_api_rejects_ids_with_encoded_newline_or_traversal():
    for path in (
        "/api/task-runs/abc%0A",
        "/api/task-runs/abc%0A/evidence/shot-1",
        f"/api/task-runs/{'a' * 32}/evidence/shot-1%0A",
        "/api/task-runs/..%2F..%2Fsecret",
    ):
        assert client.get(path).status_code in {400, 404}, path
    assert client.get("/api/task-runs/abc%0A").status_code == 400


# --- planner claims are corroborated by the trace ----------------------------------------------------


def _use_planner(monkeypatch, report):
    async def planner(handle):
        return report

    monkeypatch.setitem(runner.PLANNERS, "navigation", planner)


@pytest.mark.parametrize("claim", ["policy", "scope"])
async def test_planner_cannot_manufacture_a_denial_it_never_received(monkeypatch, claim):
    _use_planner(monkeypatch, PlannerReport(StopReason.REQUIRED_STEP_BLOCKED, blocked_by=claim))
    record = await run_task("nav-contact-accessible", "keyboard")
    assert record.counts.total_steps == 0
    assert record.outcome.status == TerminalStatus.NOT_OBSERVED
    assert record.outcome.restrictions.required_step_blocked_by is None


async def test_planner_cannot_relabel_a_real_policy_denial_as_scope(monkeypatch):
    from app.personas.library import create_custom_persona
    from app.personas.schema import BaseProfileId, CustomPersonaRequest

    persona = create_custom_persona(CustomPersonaRequest(
        base_profile_id=BaseProfileId.KEYBOARD, display_name="Narrowed", remove_actions=[ActionType.KEY_PRESS]))

    async def mislabeling_planner(handle):
        result = await handle.act(ActionType.KEY_PRESS, key=AllowedKey.TAB)
        assert result.outcome.value == "denied_by_persona"
        return PlannerReport(StopReason.REQUIRED_STEP_BLOCKED, blocked_by="scope")

    monkeypatch.setitem(runner.PLANNERS, "navigation", mislabeling_planner)
    record = await run_task("nav-contact-accessible", persona.id)
    assert record.outcome.status != TerminalStatus.SCOPE_DENIED
    assert record.outcome.restrictions.required_step_blocked_by is None
    assert record.outcome.restrictions.policy_denials == 1  # the truth is still recorded


async def test_a_claimed_success_without_state_change_is_not_success(monkeypatch):
    _use_planner(monkeypatch, PlannerReport(StopReason.COMPLETED, claimed_answer="anything"))
    record = await run_task("nav-contact-accessible", "keyboard")
    assert record.outcome.status != TerminalStatus.SUCCESS


# --- record / trace integrity ------------------------------------------------------------------------


def _mutations():
    def counts(**change):
        return lambda d: d["counts"].update(change)

    return {
        "total_steps": counts(total_steps=99),
        "denied_attempts": counts(denied_attempts=7),
        "interactions": counts(interactions=0),
        "observations": counts(observations=99),
        "network_denials": counts(network_denials=3),
        "sequence_gap": lambda d: d["trace"].pop(1),
        "sequence_duplicate": lambda d: d["trace"][3].update(sequence=2),
        "evidence_wrong_event": lambda d: d["evidence"][0].update(sequence=1),
        "evidence_duplicate": lambda d: d["evidence"].append(dict(d["evidence"][0])),
        "executed_event_without_decision": lambda d: d["trace"][0].update(persona_decision=None),
        "executed_event_with_denying_scope": lambda d: d["trace"][0]["scope_decision"].update(allowed=False),
    }


async def test_inconsistent_records_are_rejected_on_validation():
    record = await run_task("form-request-accessible", "low_vision")  # has evidence, no denials
    assert record.evidence
    assert TaskRunRecord.model_validate_json(record.model_dump_json())  # control: untouched record is fine
    for name, mutate in _mutations().items():
        document = json.loads(record.model_dump_json())
        mutate(document)
        with pytest.raises(ValueError):
            TaskRunRecord.model_validate_json(json.dumps(document))
            pytest.fail(f"mutation {name!r} was accepted")


async def test_barrier_evidence_must_reference_the_trace():
    record = await run_task("nav-contact-inaccessible", "keyboard")
    assert record.outcome.barrier is not None
    document = json.loads(record.model_dump_json())
    document["outcome"]["barrier"]["evidence_sequences"].append(999)
    with pytest.raises(ValueError):
        TaskRunRecord.model_validate_json(json.dumps(document))


async def test_a_tampered_stored_row_is_treated_as_absent(isolated_runtime):
    record = await run_task("nav-contact-accessible", "keyboard", persist=storage.save_task_run)
    assert storage.load_task_run(record.run_id) is not None
    document = json.loads(record.model_dump_json())
    document["counts"]["total_steps"] += 5
    with sqlite3.connect(isolated_runtime / "scans.sqlite3") as conn:
        conn.execute("UPDATE task_runs SET document=? WHERE id=?", (json.dumps(document), record.run_id))
    assert storage.load_task_run(record.run_id) is None
    assert client.get(f"/api/task-runs/{record.run_id}").status_code == 404
    assert all(item["run_id"] != record.run_id for item in client.get("/api/task-runs").json()["runs"])


async def test_denied_and_budget_runs_still_satisfy_the_integrity_rules():
    from app.personas.library import create_custom_persona
    from app.personas.schema import BaseProfileId, CustomPersonaRequest

    persona = create_custom_persona(CustomPersonaRequest(
        base_profile_id=BaseProfileId.KEYBOARD, display_name="No text", remove_actions=[ActionType.TEXT_ENTRY]))
    record = await run_task("form-request-accessible", persona.id, persist=storage.save_task_run)
    assert record.outcome.status == TerminalStatus.POLICY_DENIED
    assert record.counts.denied_attempts >= 1
    assert storage.load_task_run(record.run_id) is not None


# --- evidence access ---------------------------------------------------------------------------------


async def test_evidence_is_scoped_to_its_own_run(isolated_runtime):
    with_shot = await run_task("form-request-accessible", "low_vision", persist=storage.save_task_run)
    without = await run_task("form-request-accessible", "keyboard", persist=storage.save_task_run)
    shot_id = with_shot.evidence[0].evidence_id
    assert client.get(f"/api/task-runs/{with_shot.run_id}/evidence/{shot_id}").status_code == 200
    # another run (which captured nothing) must not serve the first run's file by id
    assert client.get(f"/api/task-runs/{without.run_id}/evidence/{shot_id}").status_code == 404
    # nor may an unrelated file name be requested inside the real run
    assert client.get(f"/api/task-runs/{with_shot.run_id}/evidence/shot-99").status_code == 404


# --- network containment: WebRTC UDP -----------------------------------------------------------------

STUN_PROBE_JS = """async (port) => {
  const pc = new RTCPeerConnection({iceServers: [{urls: 'stun:127.0.0.1:' + port}]});
  pc.createDataChannel('x');
  await pc.setLocalDescription(await pc.createOffer());
  await new Promise(resolve => setTimeout(resolve, 2000));
  pc.close();
}"""


class _UdpListener:
    """Loopback-only listener: counts datagrams a page manages to emit."""

    def __init__(self):
        self.received = 0
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.bind(("127.0.0.1", 0))
        self._sock.settimeout(0.3)
        self.port = self._sock.getsockname()[1]
        self._stop = False
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        while not self._stop:
            try:
                self._sock.recvfrom(4096)
                self.received += 1
            except socket.timeout:
                continue
            except OSError:
                return

    def close(self):
        self._stop = True
        self._thread.join(timeout=2)
        self._sock.close()


async def _probe_webrtc(page: Page, listener: _UdpListener) -> None:
    try:
        await page.evaluate(STUN_PROBE_JS, listener.port)
    except PlaywrightError:
        pass  # WebRTC unavailable is also contained


async def test_task_sandbox_page_script_cannot_send_udp_via_webrtc():
    task = get_task("nav-contact-accessible")
    listener = _UdpListener()
    try:
        async with open_sandbox(task.scope, get_fixture_site(task.scope.fixture_id)) as sandbox:
            await _probe_webrtc(sandbox.page, listener)
    finally:
        listener.close()
    assert listener.received == 0


async def test_legacy_scanner_browser_page_script_cannot_send_udp_via_webrtc():
    listener = _UdpListener()
    try:
        async with launch_browser() as browser:
            page = await browser.new_page()
            await _probe_webrtc(page, listener)
    finally:
        listener.close()
    assert listener.received == 0


# --- legacy browser lifecycle (fakes: no real browser, fully deterministic) ---------------------------


class _Fakes:
    def __init__(self, *, start_delay=0.0, launch_delay=0.0, stop_delay=0.0, close_error=False):
        self.log: list[str] = []
        self.launch_kwargs: dict = {}
        self.stop_entered = asyncio.Event()
        outer = self

        class Browser_:
            async def close(self):
                outer.log.append("browser.close")
                if close_error:
                    raise PlaywrightError("close failed")

        class Chromium:
            async def launch(self, **kwargs):
                outer.launch_kwargs = kwargs
                await asyncio.sleep(launch_delay)
                outer.log.append("browser.launched")
                return Browser_()

        class Playwright_:
            chromium = Chromium()

            async def stop(self):
                outer.stop_entered.set()
                await asyncio.sleep(stop_delay)
                outer.log.append("pw.stop")

        class Starter:
            async def start(self):
                await asyncio.sleep(start_delay)
                outer.log.append("pw.started")
                return Playwright_()

        self.starter = Starter()


def _install(monkeypatch, fakes):
    monkeypatch.setattr(scanner_browser, "async_playwright", lambda: fakes.starter)


async def _use_browser_for_a_while():
    async with launch_browser():
        await asyncio.sleep(30)


async def test_legacy_launch_passes_the_webrtc_containment_flag(monkeypatch):
    fakes = _Fakes()
    _install(monkeypatch, fakes)
    async with launch_browser():
        pass
    assert "--force-webrtc-ip-handling-policy=disable_non_proxied_udp" in fakes.launch_kwargs["args"]


async def test_legacy_failing_browser_close_does_not_skip_driver_stop(monkeypatch):
    fakes = _Fakes(close_error=True)
    _install(monkeypatch, fakes)
    async with launch_browser():
        pass  # exit normally; close() raises inside teardown
    assert fakes.log == ["pw.started", "browser.launched", "browser.close", "pw.stop"]


async def test_legacy_cancel_while_driver_is_starting_still_stops_it(monkeypatch):
    fakes = _Fakes(start_delay=0.3)
    _install(monkeypatch, fakes)
    task = asyncio.create_task(_use_browser_for_a_while())
    await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert fakes.log == ["pw.started", "pw.stop"]


async def test_legacy_cancel_while_browser_is_launching_closes_everything(monkeypatch):
    fakes = _Fakes(launch_delay=0.3)
    _install(monkeypatch, fakes)
    task = asyncio.create_task(_use_browser_for_a_while())
    await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert fakes.log == ["pw.started", "browser.launched", "browser.close", "pw.stop"]


async def test_legacy_cancel_during_teardown_still_completes_it(monkeypatch):
    fakes = _Fakes(stop_delay=0.3)
    _install(monkeypatch, fakes)

    async def enter_and_leave():
        async with launch_browser():
            pass

    task = asyncio.create_task(enter_and_leave())
    await asyncio.wait_for(fakes.stop_entered.wait(), timeout=5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert fakes.log[-1] == "pw.stop"  # teardown finished even though the caller was cancelled


async def test_legacy_scan_cancelled_during_teardown_stops_the_real_driver(monkeypatch):
    """End to end with a real browser: the scan is cancelled exactly while Playwright stops."""
    from app.scanner import scan_site

    entered = asyncio.Event()
    finished = []
    real_stop = scanner_browser.stop_playwright

    async def slow_stop(playwright):
        entered.set()
        await asyncio.sleep(0.2)
        await real_stop(playwright)
        finished.append(True)

    monkeypatch.setattr(scanner_browser, "stop_playwright", slow_stop)
    task = asyncio.create_task(scan_site("demo://accessible"))
    await asyncio.wait_for(entered.wait(), timeout=120)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert finished == [True]
    gc.collect()


# --- what a Checkpoint 6 planner can reach ------------------------------------------------------------

PRIVILEGED = (Page, Browser, BrowserContext, TaskExecutor, PageGateway, TrustedProbe, Sandbox, FixtureSite)
_LEAVES = (str, bytes, int, float, bool, type(None), Enum, Path)


def public_object_graph(root):
    """Everything reachable through public (non-underscore) attributes and containers."""
    seen, stack, found = set(), [root], []
    while stack:
        item = stack.pop()
        if id(item) in seen:
            continue
        seen.add(id(item))
        found.append(item)
        if isinstance(item, _LEAVES):
            continue
        if isinstance(item, dict):
            stack.extend(item.values())
        elif isinstance(item, (list, tuple, set, frozenset)):
            stack.extend(item)
        else:
            stack.extend(v for k, v in getattr(item, "__dict__", {}).items() if not k.startswith("_"))
    return found


def _handle_and_executor():
    from test_task_executor import FORM, make_executor

    executor, gateway = make_executor()
    return PlannerHandle(executor, FORM, executor._persona), executor, gateway


async def test_planner_visible_objects_never_contain_privileged_interfaces():
    handle, executor, gateway = _handle_and_executor()
    from test_task_executor import prop

    visible = [handle]
    for action, params in [(ActionType.KEY_PRESS, {"key": AllowedKey.TAB}), (ActionType.OBSERVE_FOCUS_STATE, {}),
                           (ActionType.OBSERVE_ARIA_SNAPSHOT, {}), (ActionType.POINTER_CLICK, {})]:
        visible.append(await handle.act(action, **params))
    visible.append(await executor.execute(prop(executor, ActionType.OBSERVE_FOCUS_STATE)))
    leaked = [type(o).__name__ for root in visible for o in public_object_graph(root) if isinstance(o, PRIVILEGED)]
    assert leaked == []


def test_planner_public_surface_is_exactly_the_typed_proposal_api():
    handle, _, _ = _handle_and_executor()
    public_attributes = {name for name in dir(handle) if not name.startswith("_")}
    assert public_attributes == {"act", "persona_allows", "task", "persona"}
    view_fields = {name for name in vars(handle.task)}
    assert view_fields == {"task_id", "task_type", "objective", "scope", "strategy"}


async def test_planner_cannot_override_identity_or_smuggle_parameters():
    handle, executor, gateway = _handle_and_executor()
    with pytest.raises(TypeError):  # run_id/sequence are supplied by the handle, never by the planner
        await handle.act(ActionType.KEY_PRESS, key=AllowedKey.TAB, run_id="c" * 32)
    with pytest.raises(TypeError):
        await handle.act(ActionType.KEY_PRESS, key=AllowedKey.TAB, sequence=9)
    for smuggled in ({"url": "https://partner.example/"}, {"script": "alert(1)"}, {"selector": "#submit"}):
        result = await handle.act(ActionType.KEY_PRESS, key=AllowedKey.TAB, **smuggled)
        assert result.outcome.value == "invalid_proposal"
    assert gateway.calls == []


def test_planner_module_imports_no_browser_verifier_or_storage_modules():
    tree = ast.parse(Path(planners.__file__).read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            imported.add(("." * node.level) + (node.module or ""))
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
    forbidden = {"playwright", "playwright.async_api", ".sandbox", ".actuator", ".verifier", ".runner",
                 ".storage", "..database", "..scanner", "..scanner.evidence", "sqlite3", "os", "subprocess"}
    assert imported.isdisjoint(forbidden), imported & forbidden


def test_trace_and_decision_models_are_immutable_for_anyone_holding_a_result():
    _, executor, _ = _handle_and_executor()
    import asyncio as _asyncio
    from test_task_executor import prop

    result = _asyncio.run(executor.execute(prop(executor, ActionType.KEY_PRESS, key=AllowedKey.TAB)))
    with pytest.raises(Exception):
        result.persona_decision.allowed = False
    with pytest.raises(Exception):
        executor.trace[0].outcome = result.outcome
