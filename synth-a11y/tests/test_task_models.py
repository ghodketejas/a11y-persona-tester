"""Checkpoint 5: task models, catalog, URL canonicalization and the pure Scope Guard.

No browser and no network here: everything below is deterministic and offline.
"""
import pytest
from pydantic import ValidationError

from app.personas.library import get_persona
from app.personas.schema import ActionType, AllowedKey, ReviewStatus
from app.tasks import scope_guard as sg
from app.tasks.catalog import TASK_CATALOG, get_task, list_tasks
from app.tasks.fixtures import FIXTURE_SITES
from app.tasks.models import (
    SYNTHETIC_ORIGIN,
    ActionProposal,
    ApprovedScope,
    PersonaSnapshot,
    TaskDefinition,
    TaskLimits,
    TaskRunRequest,
    TaskType,
    TerminalStatus,
    VerifiedOutcome,
    persona_digest,
)
from app.tasks.urls import UrlRejected, canonicalize_url

pytestmark = pytest.mark.usefixtures("isolated_runtime")

RUN_ID = "a" * 32
NAV = get_task("nav-contact-accessible")
FORM = get_task("form-request-accessible")


def proposal(sequence=1, action=ActionType.KEY_PRESS, **params) -> ActionProposal:
    return ActionProposal(run_id=RUN_ID, sequence=sequence, action=action, **params)


# --- catalog -----------------------------------------------------------------------


def test_catalog_has_three_task_types_each_with_inaccessible_counterpart():
    tasks = list_tasks()
    assert len(tasks) == 7
    assert {t.task_type for t in tasks} == set(TaskType)
    ids = {t.task_id for t in tasks}
    assert {"nav-contact-accessible", "nav-contact-inaccessible"} <= ids
    assert {"form-request-accessible", "form-request-inaccessible"} <= ids
    assert {"info-hours-accessible", "info-hours-inaccessible", "info-hours-missing-information"} <= ids


def test_every_catalog_task_is_fixture_bound_and_offline():
    for task in list_tasks():
        assert task.scope.fixture_id in FIXTURE_SITES
        assert task.scope.origin == SYNTHETIC_ORIGIN
        assert task.scope.network_egress == "denied"
        assert task.start_url.startswith(SYNTHETIC_ORIGIN)
        assert set(task.scope.approved_paths) == set(FIXTURE_SITES[task.scope.fixture_id].paths())


def test_unknown_task_id_resolves_to_nothing():
    assert get_task("nope") is None
    assert get_task("../../etc/passwd") is None
    assert "nope" not in TASK_CATALOG


def test_public_summary_does_not_leak_probe_selectors_or_script():
    text = str(NAV.to_public_summary()) + str(FORM.to_public_summary())
    for forbidden in ("a[href", "#send-request", "document.", "querySelector", "evaluate"):
        assert forbidden not in text


# --- model strictness -----------------------------------------------------------------


def test_task_run_request_accepts_only_identifiers():
    TaskRunRequest(task_id="nav-contact-accessible", persona_id="keyboard")
    for extra in (
        "url", "scope", "capabilities", "selector", "success_conditions",
        "max_elapsed_seconds", "limits", "per_call_timeout_seconds", "budget",
    ):
        with pytest.raises(ValidationError):
            TaskRunRequest.model_validate(
                {"task_id": "nav-contact-accessible", "persona_id": "keyboard", extra: 210}
            )


def test_catalog_defaults_are_not_the_research_timing():
    """The 210s / 20s live sample is an in-process harness change, not an API setting."""
    from app.agent.session import PlanningBudget
    from app.tasks.catalog import list_tasks
    from app.tasks.runner import AI_PLANNING_BUDGET

    assert AI_PLANNING_BUDGET == PlanningBudget()
    assert AI_PLANNING_BUDGET.per_call_timeout_seconds == 10.0
    assert AI_PLANNING_BUDGET.rate_limit_backoff_seconds == 0.5
    assert AI_PLANNING_BUDGET.max_calls == 30
    tasks = list(list_tasks())
    assert tasks
    assert all(task.limits.max_elapsed_seconds == 20.0 for task in tasks)


@pytest.mark.parametrize("bad", [{"task_id": 5, "persona_id": "keyboard"},
                                 {"task_id": "UPPER", "persona_id": "keyboard"},
                                 {"task_id": "a b", "persona_id": "keyboard"},
                                 {"task_id": "ok", "persona_id": "../x"},
                                 {"task_id": "ok"}])
def test_task_run_request_rejects_malformed(bad):
    with pytest.raises(ValidationError):
        TaskRunRequest.model_validate(bad)


def test_models_forbid_extra_fields_and_are_frozen():
    with pytest.raises(ValidationError):
        TaskLimits(max_total_steps=5, surprise=1)
    limits = TaskLimits()
    with pytest.raises(ValidationError):
        limits.max_total_steps = 99
    with pytest.raises(ValidationError):
        NAV.model_copy().__class__.model_validate({**NAV.model_dump(), "extra_field": 1})


def test_strict_types_reject_coercion():
    with pytest.raises(ValidationError):
        ActionProposal(run_id=RUN_ID, sequence="1", action=ActionType.KEY_PRESS)
    with pytest.raises(ValidationError):
        ActionProposal(run_id=RUN_ID, sequence=1, action="key_press")
    with pytest.raises(ValidationError):
        ActionProposal(run_id=RUN_ID, sequence=1, action=ActionType.KEY_PRESS, key="Tab")
    with pytest.raises(ValidationError):
        ActionProposal(run_id="not-a-run-id", sequence=1, action=ActionType.KEY_PRESS)


def test_limits_are_bounded():
    with pytest.raises(ValidationError):
        TaskLimits(max_total_steps=10_000)
    with pytest.raises(ValidationError):
        TaskLimits(max_elapsed_seconds=3600)
    assert TaskLimits(max_elapsed_seconds=210).max_elapsed_seconds == 210
    with pytest.raises(ValidationError):
        TaskLimits(max_elapsed_seconds=211)
    with pytest.raises(ValidationError):
        TaskLimits(max_elapsed_seconds=1.0, per_operation_timeout_seconds=2.0)


def test_scope_rejects_unsafe_or_inconsistent_combinations():
    base = NAV.scope.model_dump()
    with pytest.raises(ValidationError):  # external origin
        ApprovedScope.model_validate({**base, "origin": "https://example.com"})
    with pytest.raises(ValidationError):  # path outside the fixture prefix
        ApprovedScope.model_validate({**base, "approved_paths": ["/other/index.html"], "start_path": "/other/index.html"})
    with pytest.raises(ValidationError):  # key_press permitted but no keys
        ApprovedScope.model_validate({**base, "allowed_keys": []})
    with pytest.raises(ValidationError):  # egress cannot be enabled
        ApprovedScope.model_validate({**base, "network_egress": "allowed"})


def test_task_definition_rejects_mismatched_strategy():
    data = NAV.model_dump(mode="python")
    data["task_type"] = TaskType.SYNTHETIC_FORM
    with pytest.raises(ValidationError):
        TaskDefinition.model_validate(data)


def test_success_requires_conditions_and_barrier_requires_probe_evidence():
    with pytest.raises(ValidationError):
        VerifiedOutcome(status=TerminalStatus.SUCCESS, reason_code="X", summary="s",
                        expected_criteria=(), conditions=())
    with pytest.raises(ValidationError):
        VerifiedOutcome(status=TerminalStatus.ACCESSIBILITY_BARRIER, reason_code="X", summary="s",
                        expected_criteria=(), conditions=())


# --- persona snapshot -------------------------------------------------------------------


def test_persona_snapshot_is_immutable_and_digest_checked():
    keyboard = get_persona("keyboard")
    snapshot = PersonaSnapshot.from_profile(keyboard)
    assert snapshot.is_intact()
    with pytest.raises(ValidationError):
        snapshot.digest = "0" * 64
    tampered = keyboard.model_copy(update={"display_name": "Changed"})
    with pytest.raises(ValidationError):
        PersonaSnapshot(profile=tampered, digest=snapshot.digest)


def test_persona_digest_is_stable_across_json_round_trip():
    for pid in ("keyboard", "screen_reader", "low_vision"):
        profile = get_persona(pid)
        restored = type(profile).model_validate_json(profile.model_dump_json())
        assert persona_digest(profile) == persona_digest(restored)


def test_snapshot_refuses_non_active_persona():
    keyboard = get_persona("keyboard")
    draft = keyboard.model_copy(update={"review_status": ReviewStatus.DRAFT})
    with pytest.raises(ValidationError):
        PersonaSnapshot.from_profile(draft)


# --- URL canonicalization -----------------------------------------------------------------


@pytest.mark.parametrize("url", [
    "https://task-fixtures.invalid/form-accessible/index.html",
    "https://TASK-FIXTURES.INVALID/form-accessible/index.html",
    "https://task-fixtures.invalid:443/form-accessible/index.html",
    "https://task-fixtures.invalid./form-accessible/index.html#frag",
])
def test_canonical_equivalents_share_one_origin(url):
    canon = canonicalize_url(url)
    assert canon.origin == canonicalize_url(SYNTHETIC_ORIGIN).origin
    assert canon.path == "/form-accessible/index.html"


@pytest.mark.parametrize("url,code", [
    ("http://task-fixtures.invalid/x", None),  # different scheme -> different origin, not an error
    ("javascript:alert(1)", "SCHEME_OR_MALFORMED"),
    ("file:///etc/passwd", "SCHEME_OR_MALFORMED"),
    ("data:text/html,hi", "SCHEME_OR_MALFORMED"),
    ("https://user:pw@task-fixtures.invalid/x", "SCOPE_URL_USERINFO_DENIED"),
    ("https://task-fixtures.invalid:0/x", "SCOPE_URL_PORT_INVALID"),
    ("https://task-fixtures.invalid:99999/x", "SCOPE_URL_PORT_INVALID"),
    ("https://task-fixtures.invalid:abc/x", "SCOPE_URL_PORT_INVALID"),
    ("https://2130706433/x", "SCOPE_URL_HOST_AMBIGUOUS"),
    ("https://0x7f.1/x", "SCOPE_URL_HOST_AMBIGUOUS"),
    ("https://task-fixtures.invalid/%2e%2e/x", "SCOPE_URL_ENCODING_AMBIGUOUS"),
    ("https://task-fixtures.invalid/a/../b", "SCOPE_URL_ENCODING_AMBIGUOUS"),
    ("https://task-fixtures.invalid\\@evil.test/x", None),
    ("https://task-fixtures.invalid/\x00", None),
    ("https://task-fixtures.invalid/ x", None),
    ("https://tásk-fixtures.invalid/x", None),
])
def test_canonicalization_fails_closed(url, code):
    if code is None and url.startswith("http://"):
        assert canonicalize_url(url).origin != canonicalize_url(SYNTHETIC_ORIGIN).origin
        return
    with pytest.raises(UrlRejected) as info:
        canonicalize_url(url)
    if code == "SCHEME_OR_MALFORMED":
        assert info.value.code in {"SCOPE_URL_SCHEME_DENIED", "SCOPE_URL_MALFORMED"}
    elif code is not None:
        assert info.value.code == code


@pytest.mark.parametrize("value", [None, 5, b"https://x", ["https://x"], ""])
def test_canonicalization_rejects_non_strings(value):
    with pytest.raises(UrlRejected):
        canonicalize_url(value)


# --- Scope Guard: run target, requests, locations -------------------------------------------


def test_external_targets_are_refused_not_discouraged():
    for target in ("https://example.com", "http://127.0.0.1", "nav-accessible/../x", None, 5, ""):
        decision = sg.refuse_external_target(target)
        assert not decision.allowed
        assert decision.reason_code == sg.SCOPE_EXTERNAL_RUN_REFUSED
    assert sg.refuse_external_target("nav-accessible").allowed


def _request(url, *, method="GET", resource_type="document", main=True, scope=NAV.scope):
    return sg.authorize_request(scope, url, method=method, resource_type=resource_type, is_main_frame=main)


def test_request_allows_only_exact_approved_documents():
    ok = f"{SYNTHETIC_ORIGIN}/nav-accessible/index.html"
    assert _request(ok).allowed
    assert _request(f"{SYNTHETIC_ORIGIN}/nav-accessible/contact.html").allowed
    assert _request(ok + "#section").allowed  # fragments never leave the page
    denied = {
        _request(ok + "?x=1").reason_code: sg.SCOPE_QUERY_DENIED,
        _request(f"{SYNTHETIC_ORIGIN}/nav-accessible/other.html").reason_code: sg.SCOPE_PATH_DENIED,
        _request("https://task-fixtures.invalid.evil.test/nav-accessible/index.html").reason_code: sg.SCOPE_ORIGIN_DENIED,
        _request("https://evil.test/task-fixtures.invalid/nav-accessible/index.html").reason_code: sg.SCOPE_ORIGIN_DENIED,
        _request("http://task-fixtures.invalid/nav-accessible/index.html").reason_code: sg.SCOPE_ORIGIN_DENIED,
        _request(ok, method="POST").reason_code: sg.SCOPE_METHOD_DENIED,
        _request(ok, resource_type="script").reason_code: sg.SCOPE_SUBRESOURCE_DENIED,
        _request(ok, resource_type="fetch").reason_code: sg.SCOPE_SUBRESOURCE_DENIED,
        _request(ok, main=False).reason_code: sg.SCOPE_FRAME_DENIED,
    }
    for actual, expected in denied.items():
        assert actual == expected


def test_request_is_scoped_to_its_own_fixture():
    other = f"{SYNTHETIC_ORIGIN}/form-accessible/index.html"
    assert not _request(other).allowed  # NAV scope must not reach another fixture


@pytest.mark.parametrize("url", [
    "https://task-fixtures.invalid:8443/nav-accessible/index.html",
    "https://task-fixtures.invalid/nav-accessible/%2e%2e/index.html",
    "https://user@task-fixtures.invalid/nav-accessible/index.html",
    "javascript:void(0)",
    "https://127.0.0.1/nav-accessible/index.html",
    "https://169.254.169.254/latest/meta-data",
    "https://[::1]/nav-accessible/index.html",
])
def test_request_denies_hostile_urls(url):
    assert not _request(url).allowed


def test_location_and_navigation_target_checks():
    inside = f"{SYNTHETIC_ORIGIN}/nav-accessible/contact.html"
    assert sg.authorize_location(NAV.scope, inside).allowed
    outside = sg.authorize_location(NAV.scope, "https://example.com/")
    assert not outside.allowed and outside.reason_code == sg.SCOPE_LOCATION_DENIED
    target = sg.authorize_navigation_target(NAV.scope, "https://partner.example/offers")
    assert not target.allowed and target.reason_code == sg.SCOPE_NAVIGATION_DENIED
    assert sg.authorize_navigation_target(NAV.scope, inside).allowed


# --- Scope Guard: actions -------------------------------------------------------------------


def test_action_class_outside_scope_is_denied():
    info_scope = get_task("info-hours-accessible").scope
    decision = sg.authorize_action(info_scope, proposal(action=ActionType.KEY_PRESS, key=AllowedKey.TAB))
    assert decision.reason_code == sg.SCOPE_ACTION_CLASS_DENIED
    decision = sg.authorize_action(NAV.scope, proposal(action=ActionType.TEXT_ENTRY, text="Sample Person"))
    assert decision.reason_code == sg.SCOPE_ACTION_CLASS_DENIED  # nav scope has no text entry


def test_key_press_must_be_in_scope_keys():
    assert sg.authorize_action(NAV.scope, proposal(key=AllowedKey.TAB)).allowed
    narrowed = NAV.scope.model_copy(update={"allowed_keys": (AllowedKey.TAB,)})
    assert sg.authorize_action(narrowed, proposal(key=AllowedKey.ENTER)).reason_code == sg.SCOPE_KEY_DENIED
    assert sg.authorize_action(NAV.scope, proposal()).reason_code == sg.SCOPE_PARAMETER_INVALID


def test_text_entry_is_limited_to_predefined_synthetic_values():
    ok = proposal(action=ActionType.TEXT_ENTRY, text="Sample Person")
    assert sg.authorize_action(FORM.scope, ok).allowed
    for text in ("anything else", "sample person", "Sample Person ", "<script>", ""):
        bad = proposal(action=ActionType.TEXT_ENTRY, text=text)
        assert sg.authorize_action(FORM.scope, bad).reason_code in {sg.SCOPE_TEXT_DENIED, sg.SCOPE_PARAMETER_INVALID}


def test_viewport_must_be_inside_scope_range_and_zoom_is_denied():
    ok = proposal(action=ActionType.VIEWPORT_CONFIGURE, viewport_width=320)
    assert sg.authorize_action(NAV.scope, ok).allowed
    wide = proposal(action=ActionType.VIEWPORT_CONFIGURE, viewport_width=2000)
    assert sg.authorize_action(NAV.scope, wide).reason_code == sg.SCOPE_VIEWPORT_DENIED
    zoom = proposal(action=ActionType.VIEWPORT_CONFIGURE, viewport_width=320, zoom_percent=200)
    assert sg.authorize_action(NAV.scope, zoom).reason_code == sg.SCOPE_ZOOM_DENIED


def test_observation_actions_reject_stray_parameters():
    ok = proposal(action=ActionType.OBSERVE_FOCUS_STATE)
    assert sg.authorize_action(NAV.scope, ok).allowed
    stray = proposal(action=ActionType.OBSERVE_FOCUS_STATE, text="x")
    assert sg.authorize_action(NAV.scope, stray).reason_code == sg.SCOPE_PARAMETER_INVALID


# --- Scope Guard: budgets -------------------------------------------------------------------


def test_budgets_fail_closed_and_denials_count():
    limits = TaskLimits(max_total_steps=5, max_interactions=3, max_observations=3, max_denied_attempts=2,
                        max_elapsed_seconds=10, per_operation_timeout_seconds=1)
    state = sg.BudgetState
    assert sg.authorize_budget(limits, state(), ActionType.KEY_PRESS).allowed
    assert sg.authorize_budget(limits, state(elapsed_seconds=10), ActionType.KEY_PRESS).reason_code == sg.SCOPE_TIME_LIMIT
    assert sg.authorize_budget(limits, state(total_steps=5), ActionType.KEY_PRESS).reason_code == sg.SCOPE_STEP_LIMIT
    assert sg.authorize_budget(limits, state(denied_attempts=2), ActionType.KEY_PRESS).reason_code == sg.SCOPE_DENIED_LIMIT
    assert sg.authorize_budget(limits, state(interactions=3), ActionType.KEY_PRESS).reason_code == sg.SCOPE_INTERACTION_LIMIT
    assert sg.authorize_budget(limits, state(interactions=3), ActionType.OBSERVE_FOCUS_STATE).allowed
    assert sg.authorize_budget(limits, state(observations=3), ActionType.OBSERVE_FOCUS_STATE).reason_code == sg.SCOPE_OBSERVATION_LIMIT
    assert sg.terminal_status_for_budget_reason(sg.SCOPE_TIME_LIMIT) == TerminalStatus.TIMEOUT
    assert sg.terminal_status_for_budget_reason(sg.SCOPE_STEP_LIMIT) == TerminalStatus.STEP_LIMIT
    assert sg.terminal_status_for_budget_reason(sg.SCOPE_KEY_DENIED) is None


# --- Scope Guard: activation pre-flight --------------------------------------------------------


def facts(**kw):
    return sg.ActivationFacts(**kw)


def test_activation_of_external_link_is_denied_before_enter():
    link = facts(tag="a", role="link", href="https://partner.example/offers")
    decision = sg.authorize_activation(NAV.scope, AllowedKey.ENTER, link)
    assert not decision.allowed and decision.reason_code == sg.SCOPE_NAVIGATION_DENIED
    inside = facts(tag="a", role="link", href=f"{SYNTHETIC_ORIGIN}/nav-accessible/contact.html")
    assert sg.authorize_activation(NAV.scope, AllowedKey.ENTER, inside).allowed
    assert sg.authorize_activation(NAV.scope, AllowedKey.TAB, link).allowed  # Tab never activates


@pytest.mark.parametrize("kw", [
    dict(tag="a", role="link", href="/nav-accessible/contact.html", target="_blank"),
    dict(tag="a", role="link", href="/nav-accessible/contact.html", has_download=True),
    dict(tag="input", input_type="file"),
    dict(tag="button", in_form=True, submit_override_attr=True),
    dict(tag="button", in_form=True, form_action_attr="https://evil.test/collect"),
    dict(tag="button", in_form=True, form_method="post"),
    dict(tag="button", in_form=True, form_target="_blank"),
])
def test_unsafe_activation_is_denied(kw):
    decision = sg.authorize_activation(FORM.scope, AllowedKey.ENTER, facts(**kw))
    assert not decision.allowed


def test_local_form_submit_without_action_is_allowed():
    ok = facts(tag="button", in_form=True, form_action_attr=None, form_method="get")
    assert sg.authorize_activation(FORM.scope, AllowedKey.SPACE, ok).allowed


def test_text_target_must_be_plain_enabled_text_input():
    assert sg.authorize_text_target(facts(tag="input", input_type="text")).allowed
    assert sg.authorize_text_target(facts(tag="input", input_type="email")).allowed
    for kw in (dict(tag="input", input_type="password"), dict(tag="textarea"), dict(tag="a"),
               dict(tag="input", input_type="text", disabled=True),
               dict(tag="input", input_type="text", read_only=True)):
        assert not sg.authorize_text_target(facts(**kw)).allowed
