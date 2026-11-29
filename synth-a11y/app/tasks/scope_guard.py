"""Scope Guard (Checkpoint 5): pure, fail-closed authorization.

The guard never touches a browser, the network or DNS. It answers one
question: "is this request / action inside the approved task scope?". A
persona permission and a scope permission are *both* required; neither implies
the other. Unknown or ambiguous input is denied with a stable ``SCOPE_*``
reason code and a sanitized message.

Residual limits (documented in the README): the guard reasons about exact
fixture resources and typed actions only. It is not a production SSRF
boundary and does not replace OS/network-level egress controls.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..personas.schema import ActionType, AllowedKey
from .models import (
    INTERACTION_KINDS,
    ActionProposal,
    ApprovedScope,
    DecisionSummary,
    TaskLimits,
    TerminalStatus,
)
from .sanitize import sanitize_text
from .urls import CanonicalUrl, UrlRejected, canonicalize_url

SCOPE_ALLOWED = "SCOPE_ALLOWED"
SCOPE_METHOD_DENIED = "SCOPE_METHOD_DENIED"
SCOPE_FRAME_DENIED = "SCOPE_FRAME_DENIED"
SCOPE_SUBRESOURCE_DENIED = "SCOPE_SUBRESOURCE_DENIED"
SCOPE_ORIGIN_DENIED = "SCOPE_ORIGIN_DENIED"
SCOPE_PATH_DENIED = "SCOPE_PATH_DENIED"
SCOPE_QUERY_DENIED = "SCOPE_QUERY_DENIED"
SCOPE_LOCATION_DENIED = "SCOPE_LOCATION_DENIED"
SCOPE_EXTERNAL_RUN_REFUSED = "SCOPE_EXTERNAL_RUN_REFUSED"
SCOPE_ACTION_CLASS_DENIED = "SCOPE_ACTION_CLASS_DENIED"
SCOPE_UNKNOWN_ACTION = "SCOPE_UNKNOWN_ACTION"
SCOPE_PARAMETER_INVALID = "SCOPE_PARAMETER_INVALID"
SCOPE_KEY_DENIED = "SCOPE_KEY_DENIED"
SCOPE_TEXT_DENIED = "SCOPE_TEXT_DENIED"
SCOPE_TEXT_TARGET_DENIED = "SCOPE_TEXT_TARGET_DENIED"
SCOPE_VIEWPORT_DENIED = "SCOPE_VIEWPORT_DENIED"
SCOPE_ZOOM_DENIED = "SCOPE_ZOOM_DENIED"
SCOPE_NAVIGATION_DENIED = "SCOPE_NAVIGATION_DENIED"
SCOPE_ACTIVATION_DENIED = "SCOPE_ACTIVATION_DENIED"
SCOPE_STEP_LIMIT = "SCOPE_STEP_LIMIT"
SCOPE_INTERACTION_LIMIT = "SCOPE_INTERACTION_LIMIT"
SCOPE_OBSERVATION_LIMIT = "SCOPE_OBSERVATION_LIMIT"
SCOPE_DENIED_LIMIT = "SCOPE_DENIED_LIMIT"
SCOPE_TIME_LIMIT = "SCOPE_TIME_LIMIT"
SCOPE_NETWORK_SIDE_EFFECT = "SCOPE_NETWORK_SIDE_EFFECT"
SCOPE_POPUP_DENIED = "SCOPE_POPUP_DENIED"
SCOPE_WEBSOCKET_DENIED = "SCOPE_WEBSOCKET_DENIED"

_BUDGET_TERMINALS = {
    SCOPE_STEP_LIMIT: TerminalStatus.STEP_LIMIT,
    SCOPE_INTERACTION_LIMIT: TerminalStatus.STEP_LIMIT,
    SCOPE_OBSERVATION_LIMIT: TerminalStatus.STEP_LIMIT,
    SCOPE_DENIED_LIMIT: TerminalStatus.STEP_LIMIT,
    SCOPE_TIME_LIMIT: TerminalStatus.TIMEOUT,
}
_TEXT_ENTRY_INPUT_TYPES = frozenset({"text", "email"})
_SUBMIT_INPUT_TYPES = frozenset({"submit", "image"})
_BLOCKED_INPUT_TYPES = frozenset({"file", "password", "hidden"})
_ACTIVATION_KEYS = frozenset({AllowedKey.ENTER, AllowedKey.SPACE})


@dataclass(frozen=True)
class GuardDecision:
    allowed: bool
    reason_code: str
    message: str

    def to_summary(self) -> DecisionSummary:
        return DecisionSummary(
            layer="scope",
            allowed=self.allowed,
            reason_code=self.reason_code,
            message=sanitize_text(self.message, 240),
        )


@dataclass(frozen=True)
class BudgetState:
    total_steps: int = 0
    interactions: int = 0
    observations: int = 0
    denied_attempts: int = 0
    elapsed_seconds: float = 0.0


@dataclass(frozen=True)
class ActivationFacts:
    """Bounded facts about the focused element, read by trusted code."""

    tag: str = ""
    role: str = ""
    input_type: str = ""
    href: str | None = None
    target: str = ""
    has_download: bool = False
    disabled: bool = False
    read_only: bool = False
    in_form: bool = False
    form_action_attr: str | None = None
    form_method: str = "get"
    form_target: str = ""
    submit_override_attr: bool = False
    element_index: int | None = None


def _allow(message: str = "Inside the approved task scope") -> GuardDecision:
    return GuardDecision(True, SCOPE_ALLOWED, message)


def _deny(code: str, message: str) -> GuardDecision:
    return GuardDecision(False, code, message)


# --- Run target ----------------------------------------------------------------


def refuse_external_target(target: object) -> GuardDecision:
    """CP5 runs are fixture-only. Anything that is not a fixture id is refused."""
    from .fixtures import is_task_fixture_id

    if isinstance(target, str) and is_task_fixture_id(target):
        return _allow("Target is a reviewed offline fixture id")
    return _deny(
        SCOPE_EXTERNAL_RUN_REFUSED,
        "Task runs are limited to reviewed offline fixtures; external targets are refused",
    )


# --- URLs and requests ---------------------------------------------------------


def authorize_request(
    scope: ApprovedScope,
    url: object,
    *,
    method: str,
    resource_type: str,
    is_main_frame: bool,
) -> GuardDecision:
    """Decide whether a browser request may be fulfilled from the fixture."""
    if not isinstance(method, str) or method.upper() != "GET":
        return _deny(SCOPE_METHOD_DENIED, "Only GET document loads are allowed")
    if resource_type != "document":
        return _deny(SCOPE_SUBRESOURCE_DENIED, "Subresource requests are denied in fixture mode")
    if not is_main_frame:
        return _deny(SCOPE_FRAME_DENIED, "Frame navigation is denied in fixture mode")
    return _authorize_document_url(scope, url, SCOPE_PATH_DENIED)


def authorize_location(scope: ApprovedScope, url: object) -> GuardDecision:
    """Decide whether the page's current URL is still inside the scope."""
    decision = _authorize_document_url(scope, url, SCOPE_LOCATION_DENIED)
    if decision.allowed:
        return decision
    return _deny(SCOPE_LOCATION_DENIED, f"Current location is outside scope: {decision.reason_code}")


def authorize_navigation_target(scope: ApprovedScope, url: object) -> GuardDecision:
    """Pre-flight check of a link target before Enter/Space is sent."""
    decision = _authorize_document_url(scope, url, SCOPE_NAVIGATION_DENIED)
    if decision.allowed:
        return decision
    return _deny(SCOPE_NAVIGATION_DENIED, f"Navigation target denied: {decision.reason_code}")


def _authorize_document_url(
    scope: ApprovedScope, url: object, path_code: str
) -> GuardDecision:
    try:
        canonical = canonicalize_url(url)
    except UrlRejected as exc:
        return _deny(exc.code, exc.message)
    return _authorize_canonical(scope, canonical, path_code)


def _authorize_canonical(
    scope: ApprovedScope, canonical: CanonicalUrl, path_code: str
) -> GuardDecision:
    if canonical.origin != _approved_origin(scope):
        return _deny(SCOPE_ORIGIN_DENIED, "Origin is not the approved synthetic origin")
    if canonical.has_query:
        return _deny(SCOPE_QUERY_DENIED, "Query strings are denied in fixture mode")
    if canonical.path not in scope.approved_paths:
        return _deny(path_code, "Path is not an approved fixture resource")
    return _allow()


def _approved_origin(scope: ApprovedScope) -> tuple[str, str, int]:
    canonical = canonicalize_url(scope.origin)
    return canonical.origin


# --- Budgets ---------------------------------------------------------------------


def authorize_budget(
    limits: TaskLimits, budget: BudgetState, action: ActionType
) -> GuardDecision:
    """Fail closed when any execution budget is exhausted (denials count)."""
    if budget.elapsed_seconds >= limits.max_elapsed_seconds:
        return _deny(SCOPE_TIME_LIMIT, "Elapsed-time budget exhausted")
    if budget.total_steps >= limits.max_total_steps:
        return _deny(SCOPE_STEP_LIMIT, "Total step budget exhausted")
    if budget.denied_attempts >= limits.max_denied_attempts:
        return _deny(SCOPE_DENIED_LIMIT, "Denied-attempt budget exhausted")
    if action in INTERACTION_KINDS and budget.interactions >= limits.max_interactions:
        return _deny(SCOPE_INTERACTION_LIMIT, "Interaction budget exhausted")
    if action not in INTERACTION_KINDS and budget.observations >= limits.max_observations:
        return _deny(SCOPE_OBSERVATION_LIMIT, "Observation budget exhausted")
    return _allow("Within execution budgets")


def terminal_status_for_budget_reason(reason_code: str) -> TerminalStatus | None:
    return _BUDGET_TERMINALS.get(reason_code)


# --- Actions ---------------------------------------------------------------------


def authorize_action(scope: ApprovedScope, proposal: ActionProposal) -> GuardDecision:
    """Check action class and parameters against the approved scope."""
    action = proposal.action
    if not isinstance(action, ActionType):
        return _deny(SCOPE_UNKNOWN_ACTION, "Unknown action type is denied")
    if action not in scope.permitted_actions:
        return _deny(SCOPE_ACTION_CLASS_DENIED, f"Action '{action.value}' is outside the task scope")
    params = proposal.action_parameters()
    checker = _PARAMETER_CHECKERS.get(action, _check_no_parameters)
    return checker(scope, params)


def _check_no_parameters(scope: ApprovedScope, params: dict) -> GuardDecision:
    if params:
        return _deny(SCOPE_PARAMETER_INVALID, "This action does not accept parameters")
    return _allow()


def _check_key_press(scope: ApprovedScope, params: dict) -> GuardDecision:
    if set(params) != {"key"}:
        return _deny(SCOPE_PARAMETER_INVALID, "key_press requires exactly a key parameter")
    if params["key"] not in scope.allowed_keys:
        return _deny(SCOPE_KEY_DENIED, "Key is not permitted by the task scope")
    return _allow()


def _check_text_entry(scope: ApprovedScope, params: dict) -> GuardDecision:
    if set(params) != {"text"}:
        return _deny(SCOPE_PARAMETER_INVALID, "text_entry requires exactly a text parameter")
    if params["text"] not in scope.allowed_text_values:
        return _deny(SCOPE_TEXT_DENIED, "Only predefined synthetic sample text is permitted")
    return _allow()


def _check_viewport(scope: ApprovedScope, params: dict) -> GuardDecision:
    if "zoom_percent" in params:
        return _deny(SCOPE_ZOOM_DENIED, "Zoom is not implemented safely and is denied")
    if set(params) != {"viewport_width"}:
        return _deny(SCOPE_PARAMETER_INVALID, "viewport_configure requires viewport_width only")
    width = params["viewport_width"]
    if not (scope.viewport_width_min <= width <= scope.viewport_width_max):
        return _deny(SCOPE_VIEWPORT_DENIED, "Viewport width is outside the task scope range")
    return _allow()


_PARAMETER_CHECKERS = {
    ActionType.KEY_PRESS: _check_key_press,
    ActionType.TEXT_ENTRY: _check_text_entry,
    ActionType.VIEWPORT_CONFIGURE: _check_viewport,
}


# --- Pre-flight checks on the focused element -----------------------------------


def authorize_activation(
    scope: ApprovedScope, key: AllowedKey, facts: ActivationFacts
) -> GuardDecision:
    """Treat Enter/Space as potentially effectful and check the focused target."""
    if key not in _ACTIVATION_KEYS:
        return _allow("Key does not activate controls")
    if facts.input_type in _BLOCKED_INPUT_TYPES:
        return _deny(SCOPE_ACTIVATION_DENIED, "Activation of this input type is denied")
    if facts.has_download or facts.target not in {"", "_self"}:
        return _deny(SCOPE_ACTIVATION_DENIED, "Download or new-context links are denied")
    if facts.tag == "a" and facts.href:
        return authorize_navigation_target(scope, facts.href)
    if facts.submit_override_attr:
        return _deny(SCOPE_ACTIVATION_DENIED, "Form submission overrides are denied")
    if _is_submit_control(facts):
        return _authorize_form_submit(facts)
    return _allow("Focused control has no navigation or submission side effect")


def _is_submit_control(facts: ActivationFacts) -> bool:
    if not facts.in_form:
        return False
    if facts.tag == "button":
        return facts.input_type in {"", "submit"}
    return facts.tag == "input" and facts.input_type in _SUBMIT_INPUT_TYPES


def _authorize_form_submit(facts: ActivationFacts) -> GuardDecision:
    if facts.form_action_attr not in (None, ""):
        return _deny(SCOPE_ACTIVATION_DENIED, "Forms with an action attribute are denied")
    if facts.form_method.lower() != "get" or facts.form_target not in {"", "_self"}:
        return _deny(SCOPE_ACTIVATION_DENIED, "Only local GET forms without a target are allowed")
    return _allow("Local form without an action attribute")


def authorize_text_target(facts: ActivationFacts) -> GuardDecision:
    """Text may only be typed into a focused plain text/email input."""
    if facts.disabled or facts.read_only:
        return _deny(SCOPE_TEXT_TARGET_DENIED, "Focused field is disabled or read-only")
    if facts.tag == "input" and facts.input_type in _TEXT_ENTRY_INPUT_TYPES:
        return _allow("Focused element is a plain text input")
    return _deny(SCOPE_TEXT_TARGET_DENIED, "Focused element cannot receive synthetic text")
