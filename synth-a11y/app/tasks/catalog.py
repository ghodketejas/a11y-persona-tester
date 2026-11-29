"""Finite, reviewed task catalog. Clients select a ``task_id``; nothing else.

Every definition is built here, validated at import time, and resolved on the
server. No task, scope, predicate or script ever comes from a client.
"""
from __future__ import annotations

from ..personas.schema import ActionType, AllowedKey
from .fixtures import FIXTURE_SITES
from .models import (
    ApprovedScope,
    BarrierKind,
    FixtureExpectation,
    FixtureVariant,
    FormConfirmationCondition,
    FormEntry,
    FormFieldKey,
    FormStrategy,
    ExpectedFieldValue,
    NavigationStrategy,
    ObservedFactCondition,
    PageTransitionCondition,
    RetrievalStrategy,
    TaskDefinition,
    TaskLimits,
    TaskType,
    TerminalStatus,
)

SAMPLE_NAME = "Sample Person"
SAMPLE_EMAIL = "sample.person@example.test"
WEEKEND_HOURS = "Sat 10:00-14:00"

_NAV_ACTIONS = (
    ActionType.KEY_PRESS,
    ActionType.VIEWPORT_CONFIGURE,
    ActionType.OBSERVE_FOCUS_STATE,
    ActionType.OBSERVE_ARIA_SNAPSHOT,
    ActionType.OBSERVE_SCREENSHOT,
)
_FORM_ACTIONS = (ActionType.TEXT_ENTRY,) + _NAV_ACTIONS
_INFO_ACTIONS = (
    ActionType.OBSERVE_ARIA_SNAPSHOT,
    ActionType.OBSERVE_SCREENSHOT,
)
_KEYS = (AllowedKey.TAB, AllowedKey.ENTER, AllowedKey.SPACE)
_STANDARD_LIMITS = TaskLimits()


def _scope(fixture_id: str, actions: tuple, **extra) -> ApprovedScope:
    site = FIXTURE_SITES[fixture_id]
    keys = _KEYS if ActionType.KEY_PRESS in actions else ()
    viewport = (
        {"viewport_width_min": 320, "viewport_width_max": 1280}
        if ActionType.VIEWPORT_CONFIGURE in actions
        else {}
    )
    return ApprovedScope(
        fixture_id=fixture_id,
        approved_paths=site.paths(),
        start_path=site.paths()[0],
        permitted_actions=actions,
        allowed_keys=keys,
        **viewport,
        **extra,
    )


def _navigation_task(fixture_id: str, variant: FixtureVariant, status: TerminalStatus, note: str) -> TaskDefinition:
    return TaskDefinition(
        task_id=f"nav-contact-{variant.value}",
        title=f"Navigate to Contact ({variant.value} fixture)",
        objective=(
            "Using only keyboard actions, reach the Contact page of the synthetic "
            "Maple Library site and confirm it loaded."
        ),
        task_type=TaskType.NAVIGATION,
        scope=_scope(fixture_id, _NAV_ACTIONS),
        limits=_STANDARD_LIMITS,
        success_conditions=(PageTransitionCondition(from_page_id="home", to_page_id="contact"),),
        barrier_rules=(BarrierKind.CONTROL_NOT_KEYBOARD_REACHABLE,),
        strategy=NavigationStrategy(target_name="Contact", expected_heading="Contact the library"),
        fixture_expectation=FixtureExpectation(variant=variant, expected_status=status, note=note),
    )


def _form_task(fixture_id: str, variant: FixtureVariant, status: TerminalStatus, note: str) -> TaskDefinition:
    return TaskDefinition(
        task_id=f"form-request-{variant.value}",
        title=f"Complete a synthetic request form ({variant.value} fixture)",
        objective=(
            "Type predefined synthetic sample values into the form and activate the "
            "local-only submit control. Nothing is sent over a network."
        ),
        task_type=TaskType.SYNTHETIC_FORM,
        scope=_scope(fixture_id, _FORM_ACTIONS, allowed_text_values=(SAMPLE_NAME, SAMPLE_EMAIL)),
        limits=_STANDARD_LIMITS,
        success_conditions=(
            FormConfirmationCondition(
                expected_values=(
                    ExpectedFieldValue(field_key=FormFieldKey.FULL_NAME, value=SAMPLE_NAME),
                    ExpectedFieldValue(field_key=FormFieldKey.EMAIL, value=SAMPLE_EMAIL),
                )
            ),
        ),
        barrier_rules=(
            BarrierKind.CONTROL_NOT_KEYBOARD_REACHABLE,
            BarrierKind.CONTROL_NOT_KEYBOARD_OPERABLE,
        ),
        strategy=FormStrategy(
            entries=(
                FormEntry(field_name="Full name", field_key=FormFieldKey.FULL_NAME, text=SAMPLE_NAME),
                FormEntry(field_name="Email", field_key=FormFieldKey.EMAIL, text=SAMPLE_EMAIL),
            ),
            submit_name="Send request",
            confirmation_text="Request recorded locally",
        ),
        fixture_expectation=FixtureExpectation(variant=variant, expected_status=status, note=note),
    )


def _info_task(fixture_id: str, variant: FixtureVariant, status: TerminalStatus, note: str) -> TaskDefinition:
    return TaskDefinition(
        task_id=f"info-hours-{variant.value.replace('_', '-')}",
        title=f"Find weekend opening hours ({variant.value.replace('_', ' ')} fixture)",
        objective=(
            "Read the weekend opening hours from a permitted semantic observation and "
            "compare them with the reviewed expected value."
        ),
        task_type=TaskType.INFORMATION_RETRIEVAL,
        scope=_scope(fixture_id, _INFO_ACTIONS),
        limits=_STANDARD_LIMITS,
        success_conditions=(
            ObservedFactCondition(fact_label="Weekend hours", expected_value=WEEKEND_HOURS),
        ),
        barrier_rules=(BarrierKind.FACT_WITHOUT_TEXT_ALTERNATIVE,),
        strategy=RetrievalStrategy(fact_label="Weekend hours"),
        fixture_expectation=FixtureExpectation(variant=variant, expected_status=status, note=note),
    )


def _build_catalog() -> dict[str, TaskDefinition]:
    acc, inacc, missing = (
        FixtureVariant.ACCESSIBLE,
        FixtureVariant.INACCESSIBLE,
        FixtureVariant.MISSING_INFORMATION,
    )
    tasks = [
        _navigation_task("nav-accessible", acc, TerminalStatus.SUCCESS,
                         "Contact is a real link reachable with Tab and Enter."),
        _navigation_task("nav-inaccessible", inacc, TerminalStatus.ACCESSIBILITY_BARRIER,
                         "Contact is a click-only div that is never focusable."),
        _form_task("form-accessible", acc, TerminalStatus.SUCCESS,
                   "Labeled fields and a native submit button."),
        _form_task("form-inaccessible", inacc, TerminalStatus.ACCESSIBILITY_BARRIER,
                   "Submit control is focusable but only responds to mouse events."),
        _info_task("info-accessible", acc, TerminalStatus.SUCCESS,
                   "Hours are exposed as text in a description list."),
        _info_task("info-inaccessible", inacc, TerminalStatus.ACCESSIBILITY_BARRIER,
                   "Hours are drawn on a canvas with no text alternative."),
        _info_task("info-missing", missing, TerminalStatus.NOT_OBSERVED,
                   "The page does not publish weekend hours at all."),
    ]
    return {task.task_id: task for task in tasks}


TASK_CATALOG: dict[str, TaskDefinition] = _build_catalog()


def get_task(task_id: str) -> TaskDefinition | None:
    """Resolve a client-supplied id to a reviewed definition (or None)."""
    return TASK_CATALOG.get(task_id) if isinstance(task_id, str) else None


def list_tasks() -> list[TaskDefinition]:
    return [TASK_CATALOG[key] for key in sorted(TASK_CATALOG)]
