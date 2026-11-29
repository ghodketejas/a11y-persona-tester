"""Keyboard barrier evidence must survive arbitrary planner sequences.

A planner (an AI proposer from Checkpoint 6) chooses which actions to propose
and in what order. Whatever it proposes, "not keyboard reachable" needs a
complete, fully observed Tab cycle with stops identified by document position,
and "not keyboard operable" needs Enter and Space each delivered while the
probed target itself held focus. Anything less is ``not_observed``.

Pages in the duplicate-label tests are test-only variants served at the paths
the task scopes already approve; nothing here widens a scope.
"""
import pytest

from app.personas.library import get_persona
from app.personas.schema import ActionType, AllowedKey
from app.tasks import runner
from app.tasks.catalog import get_task
from app.tasks.fixtures import FIXTURE_SITES, FixturePage, FixtureSite
from app.tasks.models import BarrierKind, TerminalStatus
from app.tasks.planners import PlannerReport, StopReason
from app.tasks.runner import execute_task, run_task

pytestmark = pytest.mark.usefixtures("isolated_runtime")

_STEPS = {
    "tab": (ActionType.KEY_PRESS, {"key": AllowedKey.TAB}),
    "shift_tab": (ActionType.KEY_PRESS, {"key": AllowedKey.SHIFT_TAB}),
    "enter": (ActionType.KEY_PRESS, {"key": AllowedKey.ENTER}),
    "space": (ActionType.KEY_PRESS, {"key": AllowedKey.SPACE}),
    "escape": (ActionType.KEY_PRESS, {"key": AllowedKey.ESCAPE}),
    "obs": (ActionType.OBSERVE_FOCUS_STATE, {}),
    "aria": (ActionType.OBSERVE_ARIA_SNAPSHOT, {}),
    "shot": (ActionType.OBSERVE_SCREENSHOT, {}),
    "type_name": (ActionType.TEXT_ENTRY, {"text": "Sample Person"}),
}


def sequence_planner(steps, stop=StopReason.TARGET_NOT_FOUND):
    """A planner that proposes exactly ``steps``, ignoring results, then stops."""
    async def planner(handle):
        for step in steps:
            if step == "narrow":
                await handle.act(ActionType.VIEWPORT_CONFIGURE,
                                 viewport_width=handle.task.scope.viewport_width_min)
                continue
            action, params = _STEPS[step]
            await handle.act(action, **params)
        return PlannerReport(stop)
    return planner


def use_planner(monkeypatch, task_id, planner):
    monkeypatch.setitem(runner.PLANNERS, get_task(task_id).task_type.value, planner)


def variant(fixture_id: str, html: str) -> FixtureSite:
    """The fixture's own path, page id and probes, with test-only markup."""
    site = FIXTURE_SITES[fixture_id]
    first = site.pages[0]
    pages = (FixturePage(first.path, first.page_id, html),) + site.pages[1:]
    return FixtureSite(site.fixture_id, pages, site.probes)


# --- arbitrary sequences on accessible fixtures: never a barrier ------------------------------

# nav-accessible Tab order: Skip link, Home, Contact, Partner offers, then the document body.
NAV_SEQUENCES = {
    "repeated_observation": ["tab", "obs", "obs"],
    "body_observed_before_any_tab": ["obs", "tab"],
    "unobserved_stops_then_body": ["tab", "tab", "tab", "tab", "tab", "obs"],
    "one_stop_skipped_then_body": ["tab", "obs", "tab", "obs", "tab", "tab", "obs", "tab", "obs"],
    "focus_moved_by_other_keys": ["tab", "obs", "shift_tab", "tab", "obs", "escape", "tab", "obs"],
    "neutral_observations_only": ["tab", "obs", "aria", "obs", "aria"],
}
# form-accessible Tab order: Full name, Email, Send request, then the document body.
FORM_SEQUENCES = {
    "submit_skipped_then_body": ["tab", "obs", "tab", "obs", "tab", "tab", "obs"],
    "activation_after_focus_left_target_observed": [
        "tab", "obs", "tab", "obs", "tab", "obs", "tab", "obs", "enter", "space"],
    "activation_after_focus_left_target_unobserved": [
        "tab", "obs", "tab", "obs", "tab", "obs", "tab", "enter", "space"],
    "typing_breaks_the_traversal": ["tab", "obs", "type_name", "tab", "obs", "tab", "tab", "obs"],
}


@pytest.mark.parametrize("name", sorted(NAV_SEQUENCES))
async def test_arbitrary_navigation_sequences_cannot_fake_an_unreachable_target(monkeypatch, name):
    use_planner(monkeypatch, "nav-contact-accessible", sequence_planner(NAV_SEQUENCES[name]))
    record = await run_task("nav-contact-accessible", "keyboard")
    assert record.outcome.status == TerminalStatus.NOT_OBSERVED, (name, record.outcome.reason_code)
    assert record.outcome.barrier is None


@pytest.mark.parametrize("name", sorted(FORM_SEQUENCES))
async def test_arbitrary_form_sequences_cannot_fake_a_keyboard_barrier(monkeypatch, name):
    planner = sequence_planner(FORM_SEQUENCES[name], StopReason.ACTIVATION_NO_EFFECT)
    use_planner(monkeypatch, "form-request-accessible", planner)
    record = await run_task("form-request-accessible", "keyboard")
    assert record.outcome.status == TerminalStatus.NOT_OBSERVED, (name, record.outcome.reason_code)
    assert record.outcome.barrier is None


@pytest.mark.parametrize("steps, expected", [
    # Layout may change the Tab order, so stops read before a resize do not count after it.
    (["tab", "obs", "narrow", "tab", "obs", "shot"], TerminalStatus.NOT_OBSERVED),
    # Resizing before the traversal keeps the trusted starting position.
    (["narrow", "tab", "obs", "tab", "obs", "shot"], TerminalStatus.ACCESSIBILITY_BARRIER),
])
async def test_viewport_change_restarts_the_traversal_chain(monkeypatch, steps, expected):
    use_planner(monkeypatch, "nav-contact-inaccessible", sequence_planner(steps))
    record = await run_task("nav-contact-inaccessible", "low_vision")
    assert record.outcome.status == expected


# --- insufficient evidence on genuinely inaccessible fixtures: not_observed, not a barrier ------


@pytest.mark.parametrize("steps", [
    ["tab", "tab", "obs"],  # reached the body, but the stop in between was never read
    ["tab", "obs", "tab"],  # traversal never shown to finish
    ["obs", "obs", "obs"],  # no Tab at all
])
async def test_unproven_traversal_on_an_inaccessible_page_is_not_a_barrier(monkeypatch, steps):
    use_planner(monkeypatch, "nav-contact-inaccessible", sequence_planner(steps))
    record = await run_task("nav-contact-inaccessible", "keyboard")
    assert record.outcome.status == TerminalStatus.NOT_OBSERVED


@pytest.mark.parametrize("steps", [
    ["tab", "obs", "tab", "obs", "tab", "obs", "enter", "tab", "space"],  # Space left the target
    ["tab", "obs", "tab", "obs", "tab", "obs", "enter", "enter"],         # Space never delivered
    ["tab", "obs", "tab", "obs", "tab", "tab", "enter", "space"],         # both keys on the body
])
async def test_activation_not_on_the_target_is_not_an_operability_barrier(monkeypatch, steps):
    use_planner(monkeypatch, "form-request-inaccessible",
                sequence_planner(steps, StopReason.ACTIVATION_NO_EFFECT))
    record = await run_task("form-request-inaccessible", "keyboard")
    assert record.outcome.status == TerminalStatus.NOT_OBSERVED
    assert record.outcome.reason_code == "ACTIVATION_EFFECT_UNCONFIRMED"


# --- genuine evidence from unusual sequences still proves the real barriers ---------------------


async def test_full_observed_cycle_with_extra_reads_proves_the_unreachable_barrier(monkeypatch):
    steps = ["obs", "tab", "aria", "obs", "obs", "tab", "obs"]
    use_planner(monkeypatch, "nav-contact-inaccessible", sequence_planner(steps))
    record = await run_task("nav-contact-inaccessible", "keyboard")
    barrier = record.outcome.barrier
    assert record.outcome.status == TerminalStatus.ACCESSIBILITY_BARRIER
    assert barrier.kind == BarrierKind.CONTROL_NOT_KEYBOARD_REACHABLE
    # The proving events are the two Tabs and the focus reads that followed them.
    assert set(barrier.evidence_sequences) == {2, 4, 6, 7}


async def test_cycle_that_wraps_back_to_a_control_proves_the_barrier(monkeypatch):
    steps = ["tab", "tab", "obs", "tab", "obs", "tab", "obs"]  # anchor on the body after a wrap
    use_planner(monkeypatch, "nav-contact-inaccessible", sequence_planner(steps))
    record = await run_task("nav-contact-inaccessible", "keyboard")
    assert record.outcome.status == TerminalStatus.ACCESSIBILITY_BARRIER


async def test_enter_and_space_each_on_the_focused_target_prove_inoperability(monkeypatch):
    steps = ["tab", "obs", "tab", "obs", "tab", "obs", "space", "aria", "obs", "enter"]
    use_planner(monkeypatch, "form-request-inaccessible",
                sequence_planner(steps, StopReason.ACTIVATION_NO_EFFECT))
    record = await run_task("form-request-inaccessible", "keyboard")
    barrier = record.outcome.barrier
    assert record.outcome.status == TerminalStatus.ACCESSIBILITY_BARRIER
    assert barrier.kind == BarrierKind.CONTROL_NOT_KEYBOARD_OPERABLE
    assert set(barrier.evidence_sequences) == {7, 10}


# --- identical labels: identity is the element, not its name ------------------------------------

_DUPLICATE_READ_MORE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>Maple Library - Home</title></head><body>
<a href="#main">Skip to main content</a>
<nav aria-label="Primary"><a href="#news-1">Read more</a> <a href="#news-2">Read more</a> {target}</nav>
<main id="main"><h1>Maple Library</h1></main></body></html>"""


async def test_two_controls_sharing_a_label_do_not_complete_a_traversal():
    """The scripted planner stops at the repeated label; that is not a finished traversal."""
    html = _DUPLICATE_READ_MORE.format(target='<a href="/nav-accessible/contact.html">Contact</a>')
    record = await execute_task(get_task("nav-contact-accessible"),
                                variant("nav-accessible", html), get_persona("keyboard"))
    assert record.outcome.status == TerminalStatus.NOT_OBSERVED
    assert record.outcome.reason_code == "TARGET_NOT_REACHED_UNCONFIRMED"


async def test_a_full_cycle_past_duplicate_labels_still_proves_an_unreachable_target(monkeypatch):
    html = _DUPLICATE_READ_MORE.format(
        target='<div id="nav-contact" onclick="location.href=\'/nav-inaccessible/contact.html\'">Contact</div>')
    steps = ["tab", "obs"] * 4  # Skip, Read more, Read more, body
    use_planner(monkeypatch, "nav-contact-inaccessible", sequence_planner(steps))
    record = await execute_task(get_task("nav-contact-inaccessible"),
                                variant("nav-inaccessible", html), get_persona("keyboard"))
    assert record.outcome.status == TerminalStatus.ACCESSIBILITY_BARRIER
    assert record.outcome.barrier.kind == BarrierKind.CONTROL_NOT_KEYBOARD_REACHABLE


async def test_enter_and_space_on_a_same_named_decoy_are_not_evidence_against_the_target():
    """The real submit works; an inert decoy with the same name comes first in Tab order."""
    site = FIXTURE_SITES["form-accessible"]
    html = site.pages[0].html.replace(
        '<button type="submit" id="send-request">',
        '<span tabindex="0">Send request</span> <button type="submit" id="send-request">',
    )
    assert html != site.pages[0].html
    record = await execute_task(get_task("form-request-accessible"),
                                variant("form-accessible", html), get_persona("keyboard"))
    assert record.outcome.status == TerminalStatus.NOT_OBSERVED
    assert record.outcome.reason_code == "ACTIVATION_EFFECT_UNCONFIRMED"
    assert record.outcome.observed.form_status_after == "idle"


# --- the trusted identity never reaches the planner ---------------------------------------------


async def test_focus_identity_is_not_part_of_the_planner_observation(monkeypatch):
    seen = []

    async def recording_planner(handle):
        await handle.act(ActionType.KEY_PRESS, key=AllowedKey.TAB)
        result = await handle.act(ActionType.OBSERVE_FOCUS_STATE)
        seen.append(dict(result.observation.data))
        return PlannerReport(StopReason.TARGET_NOT_FOUND)

    use_planner(monkeypatch, "nav-contact-accessible", recording_planner)
    await run_task("nav-contact-accessible", "keyboard")
    assert seen and seen[0]["name"] == "Skip to main content"
    assert "element_index" not in seen[0]
