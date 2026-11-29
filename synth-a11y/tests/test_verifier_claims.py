"""Checkpoint 6: verification of planner claims must hold against an adversarial planner.

An AI planner chooses what to propose and what to claim. These tests drive the real
runner, executor and verifier on reviewed fixtures (or test-only variants served at
the paths the scopes already approve) with planners that try to manufacture an
outcome: a retrieval answer found next to the wrong label, a "required step was
blocked" claim backed only by an unrelated denial, or a block claim after the task
had actually succeeded.
"""
import pytest

from app.personas.library import create_custom_persona, get_persona
from app.personas.schema import ActionType, AllowedKey, BaseProfileId, CustomPersonaRequest
from app.tasks import runner
from app.tasks.catalog import WEEKEND_HOURS, get_task
from app.tasks.executor import PreflightDenial
from app.tasks.fixtures import FIXTURE_SITES, FixturePage, FixtureSite, ProbeRole
from app.tasks.models import TerminalStatus
from app.tasks.planners import PlannerReport, StopReason
from app.tasks.runner import execute_task, run_task
from app.tasks.verifier import _denial_blocks_required_operation

pytestmark = pytest.mark.usefixtures("isolated_runtime")

TAB = (ActionType.KEY_PRESS, {"key": AllowedKey.TAB})
ENTER = (ActionType.KEY_PRESS, {"key": AllowedKey.ENTER})
FOCUS = (ActionType.OBSERVE_FOCUS_STATE, {})
ARIA = (ActionType.OBSERVE_ARIA_SNAPSHOT, {})


def scripted(steps, report):
    async def planner(handle):
        for action, params in steps:
            await handle.act(action, **params)
        return report
    return planner


def use(monkeypatch, task_id, planner):
    monkeypatch.setitem(runner.PLANNERS, get_task(task_id).task_type.value, planner)


def variant(fixture_id: str, html: str, index: int = 0) -> FixtureSite:
    site = FIXTURE_SITES[fixture_id]
    pages = list(site.pages)
    pages[index] = FixturePage(pages[index].path, pages[index].page_id, html)
    return FixtureSite(site.fixture_id, tuple(pages), site.probes)


def custom(base=BaseProfileId.KEYBOARD, **narrowing):
    return create_custom_persona(CustomPersonaRequest(base_profile_id=base, display_name="Narrowed", **narrowing))


def info_page(body: str) -> str:
    return f'<!doctype html><html lang="en"><head><title>Visiting</title></head><body><main>{body}</main></body></html>'


# --- retrieval: the value must be the one paired with the requested label -----------------------------------

DECOY_SENTENCE = info_page(
    "<h1>Visiting Maple Library</h1><p>Weekend hours used to be Sat 10:00-14:00.</p>"
    "<dl><dt>Weekend hours</dt><dd id=\"weekend-hours\">Closed</dd></dl>"
)
DECOY_OTHER_LABEL = info_page(
    "<h1>Visiting Maple Library</h1>"
    "<dl><dt>Holiday hours</dt><dd>Sat 10:00-14:00</dd>"
    "<dt>Weekend hours</dt><dd id=\"weekend-hours\">Sun 12:00-13:00</dd></dl>"
)


@pytest.mark.parametrize("html, shown", [(DECOY_SENTENCE, "Closed"), (DECOY_OTHER_LABEL, "Sun 12:00-13:00")],
                         ids=["sentence", "other_label"])
async def test_expected_value_found_elsewhere_on_the_page_is_not_success(monkeypatch, html, shown):
    """Fails against the CP5 substring check: the expected text is present, just not as the labeled value."""
    task = get_task("info-hours-accessible")
    use(monkeypatch, task.task_id, scripted([ARIA], PlannerReport(StopReason.COMPLETED, claimed_answer=WEEKEND_HOURS)))
    record = await execute_task(task, variant("info-accessible", html), get_persona("keyboard"))
    assert record.outcome.status == TerminalStatus.NOT_OBSERVED
    assert record.outcome.reason_code == "OBSERVED_VALUE_MISMATCH"
    assert "paired with 'Weekend hours' in a permitted observation: False" in record.outcome.conditions[0].detail
    observed = record.outcome.observed  # evidence is what the page showed for the label; the claim is kept apart
    assert (observed.observed_fact, observed.claimed_value) == (shown, WEEKEND_HOURS)


@pytest.mark.parametrize("claim", ["Mon-Fri 08:00-20:00", "Weekend hours", "Sat 10:00-14:00 "])
async def test_wrong_label_or_altered_value_is_not_success(monkeypatch, claim):
    report = PlannerReport(StopReason.COMPLETED, claimed_answer=claim)
    use(monkeypatch, "info-hours-accessible", scripted([ARIA], report))
    record = await run_task("info-hours-accessible", "keyboard")
    assert record.outcome.status == TerminalStatus.NOT_OBSERVED


@pytest.mark.parametrize("task_id", ["info-hours-accessible", "info-hours-missing-information",
                                     "info-hours-inaccessible"])
async def test_fabricated_answer_without_any_observation_is_never_success(monkeypatch, task_id):
    use(monkeypatch, task_id, scripted([], PlannerReport(StopReason.COMPLETED, claimed_answer=WEEKEND_HOURS)))
    record = await run_task(task_id, "keyboard")
    assert record.outcome.status == TerminalStatus.NOT_OBSERVED and record.outcome.barrier is None
    assert record.outcome.observed.observed_fact is None  # never observed, so never recorded as observed
    assert record.outcome.observed.claimed_value == WEEKEND_HOURS


async def test_correctly_paired_value_is_still_success(monkeypatch):
    use(monkeypatch, "info-hours-accessible",
        scripted([ARIA], PlannerReport(StopReason.COMPLETED, claimed_answer=WEEKEND_HOURS)))
    record = await run_task("info-hours-accessible", "screen_reader")
    assert record.outcome.status == TerminalStatus.SUCCESS


# --- block claims must be tied to a required step ---------------------------------------------------------


@pytest.mark.parametrize("persona_id, steps, claim", [
    # screenshot is not needed for navigation and is denied for this profile
    ("screen_reader", [(ActionType.OBSERVE_SCREENSHOT, {})], "policy"),
    # Escape is outside the task's keys (persona allows it, scope denies it)
    ("keyboard", [(ActionType.KEY_PRESS, {"key": AllowedKey.ESCAPE})], "scope"),
    # Shift+Tab is outside the task's keys
    ("keyboard", [(ActionType.KEY_PRESS, {"key": AllowedKey.SHIFT_TAB})], "scope"),
    # a viewport outside the persona's range is not a step this task needs
    ("low_vision", [(ActionType.VIEWPORT_CONFIGURE, {"viewport_width": 2000})], "policy"),
])
async def test_unrelated_denial_cannot_back_a_block_claim(monkeypatch, persona_id, steps, claim):
    """Fails against the CP5 rule, which accepted any denial of the claimed layer."""
    report = PlannerReport(StopReason.REQUIRED_STEP_BLOCKED, blocked_by=claim)
    use(monkeypatch, "nav-contact-accessible", scripted(steps, report))
    record = await run_task("nav-contact-accessible", persona_id)
    assert record.outcome.status == TerminalStatus.NOT_OBSERVED, record.outcome.reason_code
    assert record.outcome.restrictions.required_step_blocked_by is None
    assert record.counts.denied_attempts == 1  # the denial itself is still recorded truthfully


async def test_unapproved_text_cannot_back_a_scope_block_claim(monkeypatch):
    steps = [TAB, FOCUS, (ActionType.TEXT_ENTRY, {"text": "hunter2"})]
    use(monkeypatch, "form-request-accessible", scripted(steps, PlannerReport(StopReason.REQUIRED_STEP_BLOCKED,
                                                                              blocked_by="scope")))
    record = await run_task("form-request-accessible", "keyboard")
    assert record.outcome.status == TerminalStatus.NOT_OBSERVED
    assert record.trace[-1].reason_code == "SCOPE_TEXT_DENIED"
    assert "hunter2" not in record.model_dump_json()  # only the length of unapproved text is kept


async def test_preflight_denial_on_an_unrelated_control_cannot_back_a_block_claim(monkeypatch):
    # Tab order: skip link, Home, Contact, Partner offers (external). Activate the external link on purpose.
    steps = [TAB, TAB, TAB, TAB, FOCUS, ENTER]
    use(monkeypatch, "nav-contact-accessible", scripted(steps, PlannerReport(StopReason.REQUIRED_STEP_BLOCKED,
                                                                             blocked_by="scope")))
    record = await run_task("nav-contact-accessible", "keyboard")
    assert record.trace[-1].reason_code == "SCOPE_NAVIGATION_DENIED"
    assert record.outcome.status == TerminalStatus.NOT_OBSERVED
    assert record.outcome.restrictions.required_step_blocked_by is None


async def test_preflight_denial_on_the_required_control_is_a_scope_restriction(monkeypatch):
    """Positive control: the Contact link itself points outside the scope, so activating it is refused."""
    task = get_task("nav-contact-accessible")
    home = FIXTURE_SITES["nav-accessible"].pages[0].html.replace(
        'href="/nav-accessible/contact.html"', 'href="https://partner.invalid/contact.html"')
    record = await execute_task(task, variant("nav-accessible", home), get_persona("keyboard"))
    assert record.outcome.status == TerminalStatus.SCOPE_DENIED
    assert record.outcome.reason_code == "REQUIRED_STEP_BLOCKED_BY_SCOPE"
    assert record.outcome.restrictions.required_step_blocked_by == "scope"
    assert record.counts.network_denials == 0  # refused before the key was sent


async def test_missing_activation_key_with_a_permitted_alternative_is_not_a_policy_block():
    no_enter = custom(remove_keys=[AllowedKey.ENTER])
    record = await run_task("nav-contact-accessible", no_enter.id)
    assert record.trace[-1].reason_code == "DENIED_KEY_NOT_ALLOWED"
    assert record.outcome.status == TerminalStatus.NOT_OBSERVED  # Space was still available


async def test_missing_every_activation_key_is_a_policy_block():
    neither = custom(remove_keys=[AllowedKey.ENTER, AllowedKey.SPACE])
    record = await run_task("nav-contact-accessible", neither.id)
    assert record.outcome.status == TerminalStatus.POLICY_DENIED
    assert record.outcome.restrictions.required_step_blocked_by == "policy"


async def test_a_block_claim_cannot_relabel_a_verified_success(monkeypatch):
    """Fails against CP5, where the block check ran before the success check."""
    no_aria = custom(remove_actions=[ActionType.OBSERVE_ARIA_SNAPSHOT])
    steps = [TAB, FOCUS, TAB, FOCUS, TAB, FOCUS, ENTER, ARIA]  # Contact is the third stop; then a denied read
    use(monkeypatch, "nav-contact-accessible", scripted(steps, PlannerReport(StopReason.REQUIRED_STEP_BLOCKED,
                                                                             blocked_by="policy")))
    record = await run_task("nav-contact-accessible", no_aria.id)
    assert record.trace[-1].outcome.value == "denied_by_persona"
    assert record.outcome.status == TerminalStatus.SUCCESS
    assert record.outcome.restrictions.required_step_blocked_by is None
    assert record.outcome.restrictions.policy_denials == 1


async def test_preflight_identity_is_never_visible_to_a_planner(monkeypatch):
    seen = []

    async def planner(handle):
        for action, params in [TAB, TAB, TAB, TAB, ENTER]:
            seen.append(await handle.act(action, **params))
        return PlannerReport(StopReason.TARGET_NOT_FOUND)

    use(monkeypatch, "nav-contact-accessible", planner)
    await run_task("nav-contact-accessible", "keyboard")
    denied = seen[-1]
    assert denied.outcome.value == "denied_by_scope" and denied.observation is None
    assert "element_index" not in repr(denied)


# --- a pre-flight denial must match the operation the task needs on that very control ---------------------

FORM_TASK = "form-request-accessible"
SAMPLE_NAME = "Sample Person"
TYPE_NAME = (ActionType.TEXT_ENTRY, {"text": SAMPLE_NAME})
SCOPE_BLOCK_CLAIM = PlannerReport(StopReason.REQUIRED_STEP_BLOCKED, blocked_by="scope")


def form_variant(**replacements) -> FixtureSite:
    """The reviewed request form with attributes added to its controls (served at the approved path)."""
    html = FIXTURE_SITES["form-accessible"].pages[0].html
    for old, new in replacements.values():
        assert old in html
        html = html.replace(old, new)
    return variant("form-accessible", html)


READ_ONLY_NAME = ('id="full-name" name="full-name"', 'id="full-name" name="full-name" readonly')
SUBMIT_WITH_FORMACTION = ('<button type="submit"', '<button type="submit" formaction="https://evil.invalid/"')
EMAIL_WITH_FORMACTION = ('id="email" name="email"', 'id="email" name="email" formaction="https://evil.invalid/"')


async def run_form(monkeypatch, site, steps, persona="keyboard"):
    use(monkeypatch, FORM_TASK, scripted(steps, SCOPE_BLOCK_CLAIM))
    return await execute_task(get_task(FORM_TASK), site, get_persona(persona))


async def test_text_entry_on_the_submit_button_is_not_a_scope_restriction(monkeypatch):
    """Fails against the first CP6 verifier: the submit button is a required control, but typing
    into it is not an operation the task needs, so its refusal proves nothing about the scope."""
    record = await run_form(monkeypatch, FIXTURE_SITES["form-accessible"], [TAB, TAB, TAB, FOCUS, TYPE_NAME])
    assert record.trace[-1].reason_code == "SCOPE_TEXT_TARGET_DENIED"
    assert record.outcome.status == TerminalStatus.NOT_OBSERVED
    assert record.outcome.restrictions.required_step_blocked_by is None
    assert record.counts.denied_attempts == 1  # still recorded truthfully


async def test_activating_a_required_field_is_not_a_scope_restriction(monkeypatch):
    """Fails against the first CP6 verifier: an override attribute on the Email field makes its
    activation unsafe, but the task never needs to activate a text field."""
    site = form_variant(email=EMAIL_WITH_FORMACTION)
    record = await run_form(monkeypatch, site, [TAB, TAB, FOCUS, ENTER])
    assert record.trace[-1].reason_code == "SCOPE_ACTIVATION_DENIED"
    assert record.outcome.status == TerminalStatus.NOT_OBSERVED
    assert record.outcome.restrictions.required_step_blocked_by is None


async def test_text_entry_on_an_unrelated_page_control_is_not_a_scope_restriction(monkeypatch):
    # A link outside the form: refused for text, and not a control the form task needs at all.
    html = FIXTURE_SITES["form-accessible"].pages[0].html.replace(
        '<main id="main">', '<a href="/form-accessible/index.html">Back to top</a><main id="main">')
    record = await run_form(monkeypatch, variant("form-accessible", html), [TAB, FOCUS, TYPE_NAME])
    assert record.trace[-1].reason_code == "SCOPE_TEXT_TARGET_DENIED"
    assert record.outcome.status == TerminalStatus.NOT_OBSERVED


async def test_text_entry_on_a_required_read_only_field_is_a_scope_restriction(monkeypatch):
    """Positive control: the Full name field cannot receive the text the task needs to type."""
    record = await run_form(monkeypatch, form_variant(name=READ_ONLY_NAME), [TAB, FOCUS, TYPE_NAME])
    assert record.trace[-1].reason_code == "SCOPE_TEXT_TARGET_DENIED"
    assert record.outcome.status == TerminalStatus.SCOPE_DENIED
    assert record.outcome.restrictions.required_step_blocked_by == "scope"


async def test_activating_a_submit_button_with_an_override_is_a_scope_restriction(monkeypatch):
    """Positive control: the only way to submit would be a form-action override that is refused."""
    record = await run_form(monkeypatch, form_variant(submit=SUBMIT_WITH_FORMACTION), [TAB, TAB, TAB, ENTER])
    assert record.trace[-1].reason_code == "SCOPE_ACTIVATION_DENIED"
    assert record.outcome.status == TerminalStatus.SCOPE_DENIED
    assert record.outcome.restrictions.required_step_blocked_by == "scope"


async def test_a_mistaken_denial_does_not_hide_a_genuine_one(monkeypatch):
    """Both kinds in one run: the genuine restriction still counts."""
    steps = [TAB, TAB, TAB, FOCUS, TYPE_NAME, ENTER]
    record = await run_form(monkeypatch, form_variant(submit=SUBMIT_WITH_FORMACTION), steps)
    assert [event.reason_code for event in record.trace[-2:]] == ["SCOPE_TEXT_TARGET_DENIED",
                                                                  "SCOPE_ACTIVATION_DENIED"]
    assert record.outcome.restrictions.required_step_blocked_by == "scope"


async def test_a_real_blocker_elsewhere_does_not_legitimise_a_mistaken_denial(monkeypatch):
    """The Full name field really is read-only, but the planner never tried it: the claim rests on
    a refusal to type into the submit button, which does not establish that restriction."""
    record = await run_form(monkeypatch, form_variant(name=READ_ONLY_NAME), [TAB, TAB, TAB, FOCUS, TYPE_NAME])
    assert record.trace[-1].reason_code == "SCOPE_TEXT_TARGET_DENIED"
    assert record.outcome.restrictions.required_step_blocked_by is None


@pytest.mark.parametrize("action, reason, expected", [
    (ActionType.TEXT_ENTRY, "SCOPE_TEXT_TARGET_DENIED", {"field": True, "submit": False}),
    (ActionType.TEXT_ENTRY, "SCOPE_ACTIVATION_DENIED", {"field": False, "submit": False}),
    (ActionType.TEXT_ENTRY, "SCOPE_NAVIGATION_DENIED", {"field": False, "submit": False}),
    (ActionType.KEY_PRESS, "SCOPE_TEXT_TARGET_DENIED", {"field": False, "submit": False}),
    (ActionType.KEY_PRESS, "SCOPE_ACTIVATION_DENIED", {"field": False, "submit": True}),
    (ActionType.KEY_PRESS, "SCOPE_NAVIGATION_DENIED", {"field": False, "submit": False}),  # a submit is not a link
    (ActionType.OBSERVE_FOCUS_STATE, "SCOPE_ACTIVATION_DENIED", {"field": False, "submit": False}),
])
def test_only_matching_action_reason_and_control_role_pairs_count(action, reason, expected):
    indices = {ProbeRole.FORM_FIELD_FULL_NAME: 10, ProbeRole.FORM_FIELD_EMAIL: 11, ProbeRole.FORM_SUBMIT: 12}
    for control, index in (("field", 10), ("field", 11), ("submit", 12)):
        verdict = _denial_blocks_required_operation(PreflightDenial(1, action, index), reason, indices)
        assert verdict is expected[control], (action, reason, control)
    assert not _denial_blocks_required_operation(PreflightDenial(1, action, 99), reason, indices)
    assert not _denial_blocks_required_operation(PreflightDenial(1, action, None), reason, indices)
