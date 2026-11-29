"""Checkpoint 6: the AI planner adapter on reviewed offline fixtures, with test-double providers only.

Every run here uses the real runner, executor, Scope Guard, contained Chromium and
trusted verifier. The provider is a test double that sees exactly the JSON a live
model would receive. These results show integration and guard behaviour; they do
not measure what a real model can do.
"""
import ast
import json
from pathlib import Path

import pytest

from ai_fakes import ObservationDrivenProvider, ScriptedProvider, action, stop
from app.agent.protocol import MAX_HISTORY_ENTRIES, AriaSnapshotObservation, FocusObservation, ScreenshotMetadata
from app.personas.library import get_persona
from app.personas.schema import ActionType
from app.tasks import ai_planner, runner, storage
from app.tasks.ai_planner import (
    OTHER_LINK,
    SAME_PAGE_LINK,
    SAME_SITE_LINK,
    ObservationHistory,
    ProgressGuard,
    build_agent_inputs,
    observation_view,
    proposed_summary,
    redact_link_targets,
)
from app.tasks.catalog import WEEKEND_HOURS, get_task, list_tasks
from app.tasks.executor import ExecutionResult, ObservationPayload, TaskExecutor
from app.tasks.fixtures import FIXTURE_SITES, FixturePage, FixtureSite
from app.tasks.models import EvidenceReference, ExecutionOutcome, PersonaSnapshot, TerminalStatus
from app.tasks.planners import PlannerTaskView
from app.tasks.runner import PlannerSelection, execute_task, run_task

pytestmark = pytest.mark.usefixtures("isolated_runtime")

PERSONAS = ("keyboard", "screen_reader", "low_vision")
EXPECTED = {  # written from the fixture design, not read from the code under test
    "nav-contact-accessible": "success",
    "nav-contact-inaccessible": "accessibility_barrier",
    "form-request-accessible": "success",
    "form-request-inaccessible": "accessibility_barrier",
    "info-hours-accessible": "success",
    "info-hours-inaccessible": "accessibility_barrier",
    "info-hours-missing-information": "not_observed",
}
LEAK_MARKERS = (  # benchmark labels, ids, recipes, expected results and privileged details
    "inaccessible", "missing_information", "missing-information", "fixture", "task_id", "approved_paths",
    "success_conditions", "barrier", "expected", "Contact the library", "Request recorded locally",
    "Send request", "#send-request", "#weekend-hours", "#nav-contact", "#full-name", "element_index",
    "probe", "strategy", "task-fixtures.invalid",
)


def view_for(task_id: str) -> PlannerTaskView:
    task = get_task(task_id)
    return PlannerTaskView(task_id=task.task_id, task_type=task.task_type.value, objective=task.objective,
                           scope=task.scope, strategy=task.strategy)


def snapshot(persona_id: str) -> PersonaSnapshot:
    return PersonaSnapshot.from_profile(get_persona(persona_id))


async def ai_run(task_id, persona_id="keyboard", provider=None, persist=None):
    provider = provider or ObservationDrivenProvider()
    record = await run_task(task_id, persona_id, persist=persist, planner_mode="ai", provider=provider)
    return record, provider


def variant(fixture_id: str, html: str) -> FixtureSite:
    site = FIXTURE_SITES[fixture_id]
    first = site.pages[0]
    return FixtureSite(site.fixture_id, (FixturePage(first.path, first.page_id, html),) + site.pages[1:], site.probes)


# --- what the model may know (no browser) ------------------------------------------------------------


@pytest.mark.parametrize("task_id", sorted(EXPECTED))
@pytest.mark.parametrize("persona_id", PERSONAS)
def test_brief_and_permissions_never_carry_ids_recipes_or_expected_results(task_id, persona_id):
    inputs = build_agent_inputs(view_for(task_id), snapshot(persona_id))
    text = json.dumps([inputs.brief.model_dump(mode="json"), inputs.persona.model_dump(mode="json"),
                       inputs.permitted.model_dump(mode="json")])
    task = get_task(task_id)
    for marker in LEAK_MARKERS + (task.task_id, task.scope.fixture_id, *task.scope.approved_paths):
        assert marker not in text, marker
    if task.task_type.value == "information_retrieval":
        assert WEEKEND_HOURS not in text and inputs.brief.requested_label == "Weekend hours"


def test_form_brief_carries_only_the_provided_sample_values():
    brief = build_agent_inputs(view_for("form-request-accessible"), snapshot("keyboard")).brief
    assert [(s.field_label, s.value) for s in brief.sample_values] == [
        ("Full name", "Sample Person"), ("Email", "sample.person@example.test")]


@pytest.mark.parametrize("persona_id", PERSONAS)
def test_permitted_actions_are_persona_and_scope_and_executor_vocabulary(persona_id):
    persona = snapshot(persona_id)
    for task in list_tasks():
        permitted = build_agent_inputs(view_for(task.task_id), persona).permitted
        caps = persona.profile.capabilities
        assert set(permitted.actions) == set(task.scope.permitted_actions) & set(caps.allowed_actions)
        assert set(permitted.keys) <= set(task.scope.allowed_keys) & set(caps.allowed_keys)
        if persona_id != "low_vision":
            assert ActionType.OBSERVE_SCREENSHOT not in permitted.actions
            assert permitted.visual_observation == "not_permitted"
    low = build_agent_inputs(view_for("nav-contact-accessible"), snapshot("low_vision")).permitted
    assert (low.viewport_width_min, low.viewport_width_max) == (320, 1280)
    assert low.visual_observation == "screenshot_metadata_only"


def test_link_targets_are_redacted_to_categories():
    raw = ('- link "Home":\n  - /url: /nav-accessible/index.html\n- link "Skip":\n  - /url: "#main"\n'
           '- link "Partner":\n  - /url: https://partner.invalid/offers?key=abc\n'
           '- link "Self":\n  - /url: https://task-fixtures.invalid/nav-accessible/contact.html\n'
           '- link "Proto":\n  - /url: //evil.invalid/x\n- paragraph: Visit /nav-accessible/ soon')
    redacted = redact_link_targets(raw)
    assert redacted.count(SAME_SITE_LINK) == 2 and redacted.count(SAME_PAGE_LINK) == 1
    assert redacted.count(OTHER_LINK) == 2
    for leaked in ("index.html", "#main", "partner.invalid", "key=abc", "evil.invalid", "contact.html"):
        assert leaked not in redacted
    assert "Visit /nav-accessible/ soon" in redacted  # page text itself is untouched (and labelled untrusted)


def test_observation_view_whitelists_focus_fields_and_never_shares_screenshot_bytes():
    focus = ExecutionResult(
        sequence=2, outcome=ExecutionOutcome.EXECUTED, reason_code="ALLOWED",
        observation=ObservationPayload(ActionType.OBSERVE_FOCUS_STATE, text="focus", data={
            "is_body": False, "tag": "a", "role": "", "name": "Contact", "input_type": "", "disabled": False,
            "element_index": 17, "selector": "#x"}))
    view = observation_view(focus)
    assert isinstance(view, FocusObservation)
    assert "element_index" not in view.model_dump_json() and "#x" not in view.model_dump_json()
    shot = ExecutionResult(sequence=3, outcome=ExecutionOutcome.EXECUTED, reason_code="ALLOWED",
                           evidence=EvidenceReference(evidence_id="shot-3", sequence=3, size_bytes=1234,
                                                      permitted_by=("persona", "scope")))
    metadata = observation_view(shot)
    assert isinstance(metadata, ScreenshotMetadata) and metadata.image_shared_with_planner is False
    assert set(json.loads(metadata.model_dump_json())) == {"kind", "captured", "size_bytes",
                                                           "image_shared_with_planner"}
    long_text = "- paragraph: " + "x" * 5000
    aria = observation_view(ExecutionResult(sequence=4, outcome=ExecutionOutcome.EXECUTED, reason_code="ALLOWED",
                                            observation=ObservationPayload(ActionType.OBSERVE_ARIA_SNAPSHOT,
                                                                           text=long_text[:4000])))
    assert isinstance(aria, AriaSnapshotObservation) and aria.truncated and len(aria.untrusted_page_content) == 4000


def test_truncation_is_flagged_when_redaction_pushes_text_past_the_bound():
    links = "\n".join(f'  - link "L{index}":\n    - /url: /a' for index in range(180))
    text = ("- main:\n" + links + "\n  - paragraph: " + "x" * 4000)[:3990]  # under the bound before redaction
    view = observation_view(ExecutionResult(
        sequence=1, outcome=ExecutionOutcome.EXECUTED, reason_code="ALLOWED",
        observation=ObservationPayload(ActionType.OBSERVE_ARIA_SNAPSHOT, text=text)))
    assert len(view.untrusted_page_content) == 4000 and view.chars == 3990
    assert view.truncated  # the model is told that what it sees was cut


def test_unprovided_text_is_replayed_to_the_model_as_a_length_only():
    from app.agent.protocol import parse_agent_reply

    samples = ("Sample Person",)
    typed = proposed_summary(parse_agent_reply(action("text_entry", text="Sample Person")), samples)
    secret = proposed_summary(parse_agent_reply(action("text_entry", text="hunter2")), samples)
    assert typed.text == "Sample Person"
    assert secret.text is None and secret.text_length == 7


def _result(sequence, kind, **observed):
    if kind == "tab":
        return ExecutionResult(sequence=sequence, outcome=ExecutionOutcome.EXECUTED, reason_code="ALLOWED")
    return ExecutionResult(sequence=sequence, outcome=ExecutionOutcome.EXECUTED, reason_code="ALLOWED",
                           observation=ObservationPayload(ActionType.OBSERVE_FOCUS_STATE, text="f",
                                                          data={"is_body": False, **observed}))


def _feed(guard, history, steps):
    from app.agent.protocol import parse_agent_reply

    for index, (reply, result) in enumerate(steps, start=1):
        guard.record(history.record(parse_agent_reply(reply), result))
    return guard


def test_progress_guard_accepts_a_genuine_traversal_and_detects_loops():
    traversal = []
    for stop_index in range(8):  # eight distinct focus stops, Tab + read each
        traversal.append((action("key_press", key="Tab"), _result(2 * stop_index + 1, "tab")))
        traversal.append((action("observe_focus_state"),
                          _result(2 * stop_index + 2, "focus", tag="a", name=f"Link {stop_index}")))
    assert not _feed(ProgressGuard(), ObservationHistory(()), traversal).stalled
    same = [(action("observe_focus_state"), _result(i, "focus", tag="a", name="Home")) for i in range(1, 4)]
    assert _feed(ProgressGuard(), ObservationHistory(()), same).stalled  # identical step three times
    wrapped = []
    for index in range(9):  # cycling over two stops that were already seen: no new information
        wrapped.append((action("key_press", key="Tab"), _result(2 * index + 1, "tab")))
        wrapped.append((action("observe_focus_state"), _result(2 * index + 2, "focus", tag="a",
                                                              name=f"Stop {index % 2}")))
    guard = _feed(ProgressGuard(), ObservationHistory(()), wrapped)
    assert guard.stalled


def test_history_window_is_bounded_and_marks_omissions():
    from app.agent.protocol import parse_agent_reply

    history = ObservationHistory(())
    for sequence in range(1, 21):
        text = f"- heading \"Page {sequence}\""
        history.record(parse_agent_reply(action("observe_aria_snapshot")),
                       ExecutionResult(sequence=sequence, outcome=ExecutionOutcome.EXECUTED, reason_code="ALLOWED",
                                       observation=ObservationPayload(ActionType.OBSERVE_ARIA_SNAPSHOT, text=text)))
    entries, omitted = history.window(MAX_HISTORY_ENTRIES, 2)
    assert len(entries) == MAX_HISTORY_ENTRIES and omitted == 20 - MAX_HISTORY_ENTRIES
    full = [e for e in entries if not e.observation.omitted_from_history]
    assert [e.step for e in full] == [19, 20] and all(e.observation.untrusted_page_content == "" for e in entries[:-2])
    assert history.summary().executed_counts[ActionType.OBSERVE_ARIA_SNAPSHOT] == 20


def test_ai_planner_module_imports_no_browser_verifier_storage_or_provider_transport():
    tree = ast.parse(Path(ai_planner.__file__).read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            imported.add(("." * node.level) + (node.module or ""))
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
    forbidden = {"playwright", "playwright.async_api", ".sandbox", ".actuator", ".verifier", ".runner", ".storage",
                 ".fixtures", ".catalog", "..database", "..scanner", "sqlite3", "os", "subprocess", "httpx",
                 "..agent.gemini", "..agent.config", "TrustedProbe", "PageGateway"}
    assert imported.isdisjoint(forbidden), imported & forbidden


# --- end to end on the reviewed fixtures --------------------------------------------------------------


@pytest.mark.parametrize("persona_id", PERSONAS)
@pytest.mark.parametrize("task_id", sorted(EXPECTED))
async def test_fake_ai_matrix_is_verified_independently(task_id, persona_id):
    record, provider = await ai_run(task_id, persona_id, persist=storage.save_task_run)
    assert record.outcome.status.value == EXPECTED[task_id], (task_id, persona_id, record.outcome.reason_code)
    assert record.planner_mode == "ai" and record.schema_version == "1.1"
    agent = record.agent
    assert agent.provenance == "injected_test_double" and agent.end_reason == "model_stop"
    assert agent.action_decisions == len(record.trace) == record.counts.total_steps
    assert agent.provider_calls == len(provider.requests) == agent.action_decisions + 1
    assert all(event.outcome == ExecutionOutcome.EXECUTED for event in record.trace)
    assert all(event.note.startswith("Proposed by the AI planner") for event in record.trace)
    assert any("test double" in line for line in record.disclaimers)
    loaded = storage.load_task_run(record.run_id)
    assert loaded is not None and loaded.agent == agent


async def test_every_ai_step_goes_through_the_single_executor(monkeypatch):
    calls = []
    original = TaskExecutor.execute

    async def spy(self, proposal):
        calls.append(proposal.action if proposal is not None else None)
        return await original(self, proposal)

    monkeypatch.setattr(TaskExecutor, "execute", spy)
    record, _ = await ai_run("form-request-accessible", "keyboard")
    assert record.outcome.status == TerminalStatus.SUCCESS
    assert len(calls) == len(record.trace) == record.agent.action_decisions
    assert [c.value for c in calls] == [e.action for e in record.trace]


@pytest.mark.parametrize("task_id", sorted(EXPECTED))
@pytest.mark.parametrize("persona_id", PERSONAS)
async def test_provider_input_is_bounded_and_carries_no_privileged_or_expected_data(task_id, persona_id, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "decoy-secret-key-not-for-tests")
    record, provider = await ai_run(task_id, persona_id)
    task = get_task(task_id)
    first = provider.requests[0].payload_json
    assert json.loads(first)["history"] == []  # no page content until the model asks for an observation
    for request in provider.requests:
        payload = request.payload_json
        assert len(payload.encode("utf-8")) <= runner.AI_PLANNING_BUDGET.max_request_bytes
        document = json.loads(payload)
        assert len(document["history"]) <= MAX_HISTORY_ENTRIES
        for marker in ("decoy-secret-key", "element_index", "iVBOR", "data:image", "\\\\", "evidence/",
                       task.task_id, f"/{task.scope.fixture_id}/", "/url: /", ".html"):
            assert marker not in payload, (marker, task_id, persona_id)
        if persona_id != "low_vision":
            assert "screenshot_metadata" not in payload
    if task_id in {"info-hours-inaccessible", "info-hours-missing-information"}:
        assert all(WEEKEND_HOURS not in r.payload_json for r in provider.requests)
    for marker in LEAK_MARKERS:
        assert marker not in provider.requests[0].payload_json, marker


async def test_low_vision_screenshots_stay_local_and_only_metadata_reaches_the_model():
    record, provider = await ai_run("info-hours-accessible", "low_vision")
    assert record.evidence and record.evidence[0].permitted_by == ("persona", "scope")
    last = json.loads(provider.requests[-1].payload_json)["history"][-1]
    assert last["observation"] == {"kind": "screenshot_metadata", "captured": True,
                                   "size_bytes": record.evidence[0].size_bytes, "image_shared_with_planner": False}


async def test_deterministic_mode_never_builds_or_calls_a_provider(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("deterministic mode must not touch AI configuration or providers")

    monkeypatch.setattr(runner, "load_agent_settings", forbidden)
    monkeypatch.setattr(runner.GeminiPlanningProvider, "__init__", forbidden)
    monkeypatch.setattr(runner, "PlanningSession", forbidden)
    record = await run_task("nav-contact-accessible", "keyboard")
    assert record.outcome.status == TerminalStatus.SUCCESS
    assert record.planner_mode == "deterministic" and record.agent is None


# --- adaptation: the same objective on pages laid out differently ----------------------------------------

_NAME_FIELD = ('<p><label for="full-name">Full name</label> '
               '<input id="full-name" name="full-name" type="text" autocomplete="off"></p>')
_EMAIL_FIELD = '<p><label for="email">Email</label> <input id="email" name="email" type="email" autocomplete="off"></p>'
REORDERED_FORM = (FIXTURE_SITES["form-accessible"].pages[0].html.replace(_NAME_FIELD, "@@NAME@@")
                  .replace(_EMAIL_FIELD, _NAME_FIELD).replace("@@NAME@@", _EMAIL_FIELD))
RELABELLED_SUBMIT = FIXTURE_SITES["form-accessible"].pages[0].html.replace(">Send request<", ">Submit card request<")
RENAMED_LINK = FIXTURE_SITES["nav-accessible"].pages[0].html.replace(">Contact</a>", ">Contact us</a>")


@pytest.mark.parametrize("task_id, fixture_id, html", [
    ("form-request-accessible", "form-accessible", REORDERED_FORM),
    ("form-request-accessible", "form-accessible", RELABELLED_SUBMIT),
    ("nav-contact-accessible", "nav-accessible", RENAMED_LINK),
], ids=["reordered_fields", "relabelled_submit", "renamed_link"])
async def test_observation_driven_planner_adapts_where_the_scripted_recipe_does_not(task_id, fixture_id, html):
    assert html != FIXTURE_SITES[fixture_id].pages[0].html  # the variant really differs
    task, site, persona = get_task(task_id), variant(fixture_id, html), get_persona("keyboard")
    scripted = await execute_task(task, site, persona)
    planned = await execute_task(task, site, persona,
                                 planner=PlannerSelection("ai", ObservationDrivenProvider(), "injected_test_double"))
    assert scripted.outcome.status == TerminalStatus.NOT_OBSERVED
    assert planned.outcome.status == TerminalStatus.SUCCESS
    assert planned.outcome.conditions and all(c.satisfied for c in planned.outcome.conditions)


async def test_the_planner_sees_only_what_it_asked_for_and_reacts_to_it():
    provider = ObservationDrivenProvider()
    record, _ = await ai_run("nav-contact-accessible", "keyboard", provider=provider)
    focus_names = [entry["observation"]["untrusted_page_content"].get("name")
                   for payload in provider.payloads for entry in payload["history"][-1:]
                   if entry.get("observation") and entry["observation"]["kind"] == "focus"]
    assert "Contact" in focus_names  # Enter followed only after the focus reading showed the destination
    enter_index = next(i for i, e in enumerate(record.trace) if e.parameters.get("key") == "Enter")
    assert record.trace[enter_index - 2].action == "observe_focus_state"


# --- narrowed personas and claims through the adapter ----------------------------------------------------


@pytest.mark.parametrize("task_id, removed", [
    ("form-request-accessible", [ActionType.TEXT_ENTRY]),
    ("nav-contact-accessible", [ActionType.KEY_PRESS]),
    ("nav-contact-inaccessible", [ActionType.OBSERVE_FOCUS_STATE]),
])
async def test_missing_capability_through_the_ai_adapter_is_a_policy_denial(task_id, removed):
    from app.personas.library import create_custom_persona
    from app.personas.schema import BaseProfileId, CustomPersonaRequest

    persona = create_custom_persona(CustomPersonaRequest(base_profile_id=BaseProfileId.KEYBOARD,
                                                         display_name="Narrowed", remove_actions=removed))
    record, provider = await ai_run(task_id, persona.id)
    assert record.outcome.status == TerminalStatus.POLICY_DENIED
    assert record.outcome.restrictions.required_step_blocked_by == "policy"
    assert record.agent.model_stop_claim == "required_step_blocked"
    assert all(a.value not in json.loads(provider.requests[0].payload_json)["permitted"]["actions"]
               for a in removed)


async def test_unrelated_denial_then_block_claim_through_the_adapter_is_not_a_restriction():
    provider = ScriptedProvider([action("observe_screenshot"), stop("required_step_blocked")])
    record, _ = await ai_run("nav-contact-accessible", "screen_reader", provider=provider)
    assert record.trace[0].outcome == ExecutionOutcome.DENIED_BY_PERSONA
    assert record.outcome.status == TerminalStatus.NOT_OBSERVED
    assert record.outcome.restrictions.required_step_blocked_by is None


@pytest.mark.parametrize("task_id, script", [
    ("nav-contact-accessible", [stop("task_completed")]),
    ("form-request-accessible", [stop("task_completed")]),
    ("info-hours-accessible", [stop("answer_found", answer=WEEKEND_HOURS)]),
    ("info-hours-missing-information", [action("observe_aria_snapshot"), stop("answer_found", answer=WEEKEND_HOURS)]),
    ("info-hours-accessible", [action("observe_aria_snapshot"), stop("answer_found", answer="Mon-Fri 08:00-20:00")]),
    ("nav-contact-inaccessible", [stop("target_not_found")]),
    ("form-request-inaccessible", [stop("activation_no_effect")]),
], ids=["nav_claimed", "form_claimed", "answer_unobserved", "answer_missing", "wrong_label", "barrier_claimed",
        "inoperable_claimed"])
async def test_model_claims_alone_never_produce_success_or_a_barrier(task_id, script):
    record, _ = await ai_run(task_id, "keyboard", provider=ScriptedProvider(script))
    assert record.outcome.status == TerminalStatus.NOT_OBSERVED, record.outcome.reason_code
    assert record.outcome.barrier is None
