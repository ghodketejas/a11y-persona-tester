"""Centralized pure policy evaluator for persona actions and observations.

A persona permission is necessary but never sufficient: future Scope Guard
(Checkpoint 5/6) must also authorize every browser action. This module is
independent of Playwright and AI providers.
"""
from __future__ import annotations

from .builtins import BUILTIN_PROFILES, get_builtin
from .schema import (
    ACTION_PARAM_ALLOWLIST,
    DOM_SHORTCUT_ACTIONS,
    POINTER_ACTIONS,
    SEMANTIC_OBSERVATIONS,
    VISUAL_OBSERVATIONS,
    ActionType,
    AllowedKey,
    BaseProfileId,
    CapabilitySet,
    CustomPersonaRequest,
    PersonaProfile,
    PolicyDecision,
    ProposedAction,
    Provenance,
    ReviewStatus,
)

REASON_ALLOWED = "ALLOWED"
REASON_UNKNOWN_ACTION = "DENIED_UNKNOWN_ACTION"
REASON_ACTION_NOT_PERMITTED = "DENIED_ACTION_NOT_IN_PROFILE"
REASON_KEY_NOT_ALLOWED = "DENIED_KEY_NOT_ALLOWED"
REASON_TEXT_TOO_LONG = "DENIED_TEXT_TOO_LONG"
REASON_TEXT_REQUIRED = "DENIED_TEXT_PARAMETER_INVALID"
REASON_POINTER_FORBIDDEN = "DENIED_POINTER_FORBIDDEN"
REASON_DOM_SHORTCUT_FORBIDDEN = "DENIED_DOM_SHORTCUT_FORBIDDEN"
REASON_VISUAL_FORBIDDEN = "DENIED_VISUAL_OBSERVATION_FORBIDDEN"
REASON_VIEWPORT_OUT_OF_RANGE = "DENIED_VIEWPORT_OUT_OF_RANGE"
REASON_ZOOM_OUT_OF_RANGE = "DENIED_ZOOM_OUT_OF_RANGE"
REASON_VIEWPORT_REQUIRED = "DENIED_VIEWPORT_PARAMETER_REQUIRED"
REASON_INVALID_PARAMETERS = "DENIED_INVALID_PARAMETERS"
REASON_AMBIGUOUS_PROFILE = "DENIED_AMBIGUOUS_PROFILE"
REASON_DRAFT_NOT_ACCEPTED = "DENIED_DRAFT_NOT_ACCEPTED"
REASON_NOT_USABLE = "DENIED_PROFILE_NOT_USABLE"
REASON_KEY_REQUIRED = "DENIED_KEY_REQUIRED"
REASON_CAPABILITY_ESCALATION = "DENIED_CAPABILITY_ESCALATION"
REASON_SEMANTIC_FORBIDDEN = "DENIED_SEMANTIC_OBSERVATION_FORBIDDEN"


def _deny(
    persona: PersonaProfile,
    action: ActionType | str,
    reason_code: str,
    message: str,
) -> PolicyDecision:
    action_name = action.value if isinstance(action, ActionType) else str(action)
    return PolicyDecision(
        allowed=False,
        reason_code=reason_code,
        message=message,
        action=action_name,
        persona_id=persona.id,
    )


def _allow(persona: PersonaProfile, action: ActionType) -> PolicyDecision:
    return PolicyDecision(
        allowed=True,
        reason_code=REASON_ALLOWED,
        message="Action permitted by persona capability profile",
        action=action.value,
        persona_id=persona.id,
    )


def evaluate_action(
    persona: PersonaProfile,
    proposal: ProposedAction,
) -> PolicyDecision:
    """Allow or deny a typed action/observation for a validated persona."""
    if persona.review_status == ReviewStatus.DRAFT:
        return _deny(
            persona,
            proposal.action,
            REASON_DRAFT_NOT_ACCEPTED,
            "Draft profiles must be reviewed and accepted before use",
        )
    if persona.review_status != ReviewStatus.ACTIVE:
        return _deny(
            persona,
            proposal.action,
            REASON_NOT_USABLE,
            "Persona is not in an active review status",
        )
    if persona.base_profile_id.value not in BUILTIN_PROFILES:
        return _deny(
            persona,
            proposal.action,
            REASON_AMBIGUOUS_PROFILE,
            "Persona references an unsupported base profile",
        )

    # Defense in depth: stored/custom profiles must never exceed their base and
    # a built-in must still carry exactly its reviewed capabilities.
    if not _capabilities_match_reviewed_base(persona):
        return _deny(
            persona,
            proposal.action,
            REASON_CAPABILITY_ESCALATION,
            "Persona capabilities escalate beyond the supported base profile",
        )

    try:
        action = ActionType(proposal.action)
    except ValueError:
        return _deny(
            persona,
            str(proposal.action),
            REASON_UNKNOWN_ACTION,
            "Unknown action type is denied (fail closed)",
        )

    caps = persona.capabilities
    if action not in caps.allowed_actions:
        return _deny(
            persona,
            action,
            REASON_ACTION_NOT_PERMITTED,
            f"Action '{action.value}' is not in this persona's allowed_actions",
        )

    if action in POINTER_ACTIONS and not caps.pointer_permitted:
        return _deny(
            persona,
            action,
            REASON_POINTER_FORBIDDEN,
            "Pointer interaction is forbidden for this persona",
        )

    if action in DOM_SHORTCUT_ACTIONS and not caps.programmatic_dom_shortcuts:
        return _deny(
            persona,
            action,
            REASON_DOM_SHORTCUT_FORBIDDEN,
            "Programmatic DOM focus/click shortcuts are forbidden",
        )

    if action in VISUAL_OBSERVATIONS and not caps.visual_only_observation:
        return _deny(
            persona,
            action,
            REASON_VISUAL_FORBIDDEN,
            "Visual-only observation is forbidden for this persona",
        )

    if action in SEMANTIC_OBSERVATIONS and not caps.semantic_observation:
        return _deny(
            persona,
            action,
            REASON_SEMANTIC_FORBIDDEN,
            "Semantic observation is forbidden for this persona",
        )

    if action == ActionType.KEY_PRESS:
        return _evaluate_key_press(persona, proposal)
    if action == ActionType.TEXT_ENTRY:
        return _evaluate_text_entry(persona, proposal)
    if action == ActionType.VIEWPORT_CONFIGURE:
        return _evaluate_viewport(persona, proposal)
    if action == ActionType.SCROLL:
        return _evaluate_scroll(persona, proposal)

    # Observations / pointer / DOM: no parameters allowed.
    irrelevant = _irrelevant_params_for_action(action, proposal)
    if irrelevant:
        return _deny(
            persona,
            action,
            REASON_INVALID_PARAMETERS,
            f"Unexpected parameters for {action.value}: {', '.join(irrelevant)}",
        )
    return _allow(persona, action)


_RAW_KNOWN_PARAMS = frozenset(
    {"key", "text", "viewport_width", "zoom_percent", "scroll_delta_y"}
)


def _present_params(proposal: ProposedAction) -> set[str]:
    """Return parameter names the proposal explicitly supplied (non-null).

    A parameter equal to its default value still counts when it was passed, so
    ``scroll_delta_y=0`` on ``key_press`` is an irrelevant parameter.
    """
    return {
        name
        for name in proposal.model_fields_set & _RAW_KNOWN_PARAMS
        if getattr(proposal, name) is not None
    }


def _irrelevant_params_for_action(
    action: ActionType, proposal: ProposedAction
) -> list[str]:
    allowed = ACTION_PARAM_ALLOWLIST.get(action)
    if allowed is None:
        return sorted(_present_params(proposal) | {"action"})
    return sorted(_present_params(proposal) - allowed)


def _evaluate_key_press(
    persona: PersonaProfile, proposal: ProposedAction
) -> PolicyDecision:
    irrelevant = _irrelevant_params_for_action(ActionType.KEY_PRESS, proposal)
    if irrelevant:
        return _deny(
            persona,
            ActionType.KEY_PRESS,
            REASON_INVALID_PARAMETERS,
            f"key_press does not accept: {', '.join(irrelevant)}",
        )
    if proposal.key is None:
        return _deny(
            persona,
            ActionType.KEY_PRESS,
            REASON_KEY_REQUIRED,
            "key_press requires an allowed key parameter",
        )
    if proposal.key not in persona.capabilities.allowed_keys:
        return _deny(
            persona,
            ActionType.KEY_PRESS,
            REASON_KEY_NOT_ALLOWED,
            f"Key '{proposal.key.value}' is not permitted for this persona",
        )
    return _allow(persona, ActionType.KEY_PRESS)


def _evaluate_text_entry(
    persona: PersonaProfile, proposal: ProposedAction
) -> PolicyDecision:
    irrelevant = _irrelevant_params_for_action(ActionType.TEXT_ENTRY, proposal)
    if irrelevant:
        return _deny(
            persona,
            ActionType.TEXT_ENTRY,
            REASON_INVALID_PARAMETERS,
            f"text_entry does not accept: {', '.join(irrelevant)}",
        )
    max_len = persona.capabilities.max_text_entry_length
    if max_len <= 0:
        return _deny(
            persona,
            ActionType.TEXT_ENTRY,
            REASON_TEXT_REQUIRED,
            "Text entry is disabled for this persona (max length 0)",
        )
    if not isinstance(proposal.text, str):
        return _deny(
            persona,
            ActionType.TEXT_ENTRY,
            REASON_TEXT_REQUIRED,
            "text_entry requires a string text parameter",
        )
    if len(proposal.text) > max_len:
        return _deny(
            persona,
            ActionType.TEXT_ENTRY,
            REASON_TEXT_TOO_LONG,
            f"Text length {len(proposal.text)} exceeds max {max_len}",
        )
    return _allow(persona, ActionType.TEXT_ENTRY)


def _evaluate_viewport(
    persona: PersonaProfile, proposal: ProposedAction
) -> PolicyDecision:
    irrelevant = _irrelevant_params_for_action(ActionType.VIEWPORT_CONFIGURE, proposal)
    if irrelevant:
        return _deny(
            persona,
            ActionType.VIEWPORT_CONFIGURE,
            REASON_INVALID_PARAMETERS,
            f"viewport_configure does not accept: {', '.join(irrelevant)}",
        )
    caps = persona.capabilities
    if proposal.viewport_width is None and proposal.zoom_percent is None:
        return _deny(
            persona,
            ActionType.VIEWPORT_CONFIGURE,
            REASON_VIEWPORT_REQUIRED,
            "viewport_configure requires viewport_width and/or zoom_percent",
        )
    if proposal.viewport_width is not None:
        if caps.viewport_width_min is None or caps.viewport_width_max is None:
            return _deny(
                persona,
                ActionType.VIEWPORT_CONFIGURE,
                REASON_VIEWPORT_OUT_OF_RANGE,
                "This persona does not define a supported viewport width range",
            )
        if not (
            caps.viewport_width_min
            <= proposal.viewport_width
            <= caps.viewport_width_max
        ):
            return _deny(
                persona,
                ActionType.VIEWPORT_CONFIGURE,
                REASON_VIEWPORT_OUT_OF_RANGE,
                (
                    f"viewport_width {proposal.viewport_width} outside "
                    f"{caps.viewport_width_min}-{caps.viewport_width_max}"
                ),
            )
    if proposal.zoom_percent is not None:
        if caps.zoom_percent_min is None or caps.zoom_percent_max is None:
            return _deny(
                persona,
                ActionType.VIEWPORT_CONFIGURE,
                REASON_ZOOM_OUT_OF_RANGE,
                "This persona does not define a supported zoom range",
            )
        if not (
            caps.zoom_percent_min <= proposal.zoom_percent <= caps.zoom_percent_max
        ):
            return _deny(
                persona,
                ActionType.VIEWPORT_CONFIGURE,
                REASON_ZOOM_OUT_OF_RANGE,
                (
                    f"zoom_percent {proposal.zoom_percent} outside "
                    f"{caps.zoom_percent_min}-{caps.zoom_percent_max}"
                ),
            )
    return _allow(persona, ActionType.VIEWPORT_CONFIGURE)


def _evaluate_scroll(
    persona: PersonaProfile, proposal: ProposedAction
) -> PolicyDecision:
    irrelevant = _irrelevant_params_for_action(ActionType.SCROLL, proposal)
    # scroll_delta_y may be 0 (default) — that is still a valid scroll proposal.
    if irrelevant:
        return _deny(
            persona,
            ActionType.SCROLL,
            REASON_INVALID_PARAMETERS,
            f"scroll does not accept: {', '.join(irrelevant)}",
        )
    return _allow(persona, ActionType.SCROLL)


def _is_strict_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _capabilities_match_reviewed_base(persona: PersonaProfile) -> bool:
    """Built-ins must equal their reviewed capabilities; others must narrow."""
    base = get_builtin(persona.base_profile_id.value)
    if base is None:
        return False
    if persona.provenance == Provenance.BUILT_IN:
        reviewed = BUILTIN_PROFILES.get(persona.id)
        return reviewed is not None and persona.capabilities == reviewed.capabilities
    return capabilities_are_subset(persona.capabilities, base.capabilities)


def capabilities_are_subset(candidate: CapabilitySet, base: CapabilitySet) -> bool:
    """True when candidate only narrows (never escalates) base capabilities."""
    if not candidate.allowed_actions.issubset(base.allowed_actions):
        return False
    if not candidate.allowed_keys.issubset(base.allowed_keys):
        return False
    if candidate.max_text_entry_length > base.max_text_entry_length:
        return False
    if candidate.pointer_permitted and not base.pointer_permitted:
        return False
    if candidate.programmatic_dom_shortcuts and not base.programmatic_dom_shortcuts:
        return False
    if candidate.visual_only_observation and not base.visual_only_observation:
        return False
    # semantic_observation may stay true or become false (narrowing only)
    if candidate.semantic_observation and not base.semantic_observation:
        return False
    if not _range_is_narrower_or_equal(
        candidate.viewport_width_min,
        candidate.viewport_width_max,
        base.viewport_width_min,
        base.viewport_width_max,
    ):
        return False
    if not _range_is_narrower_or_equal(
        candidate.zoom_percent_min,
        candidate.zoom_percent_max,
        base.zoom_percent_min,
        base.zoom_percent_max,
    ):
        return False
    return True


def _range_is_narrower_or_equal(
    cand_min: int | None,
    cand_max: int | None,
    base_min: int | None,
    base_max: int | None,
) -> bool:
    """Candidate range must be within base. Adding a range where base has none
    is an escalation. Removing a range (None) where base had one is narrowing.
    """
    if cand_min is None and cand_max is None:
        return True
    if base_min is None or base_max is None:
        # Base has no range; candidate introducing one expands capability.
        return False
    if cand_min is None or cand_max is None:
        return False
    return cand_min >= base_min and cand_max <= base_max


def apply_custom_narrowing(request: CustomPersonaRequest) -> CapabilitySet:
    """Build capabilities by monotonically narrowing a built-in base profile."""
    base_profile = get_builtin(request.base_profile_id.value)
    if base_profile is None:
        raise ValueError("Unsupported base profile")
    base = base_profile.capabilities

    actions = set(base.allowed_actions) - set(request.remove_actions)
    keys = set(base.allowed_keys) - set(request.remove_keys)

    max_text = base.max_text_entry_length
    if request.max_text_entry_length is not None:
        max_text = min(max_text, request.max_text_entry_length)

    pointer = base.pointer_permitted and not request.disable_pointer
    if not pointer:
        actions -= POINTER_ACTIONS

    dom_shortcuts = base.programmatic_dom_shortcuts and not request.disable_dom_shortcuts
    if not dom_shortcuts:
        actions -= DOM_SHORTCUT_ACTIONS

    visual = base.visual_only_observation and not request.disable_visual_observation
    if not visual:
        actions -= VISUAL_OBSERVATIONS

    vw_min = base.viewport_width_min
    vw_max = base.viewport_width_max
    if request.viewport_width_min is not None or request.viewport_width_max is not None:
        if vw_min is None or vw_max is None:
            raise ValueError(
                "Cannot set viewport bounds on a base profile without viewport support"
            )
        new_min = request.viewport_width_min if request.viewport_width_min is not None else vw_min
        new_max = request.viewport_width_max if request.viewport_width_max is not None else vw_max
        if new_min < vw_min or new_max > vw_max or new_min > new_max:
            raise ValueError("Viewport bounds must narrow within the base range")
        vw_min, vw_max = new_min, new_max

    zoom_min = base.zoom_percent_min
    zoom_max = base.zoom_percent_max
    if request.zoom_percent_min is not None or request.zoom_percent_max is not None:
        if zoom_min is None or zoom_max is None:
            raise ValueError(
                "Cannot set zoom bounds on a base profile without zoom support"
            )
        new_min = request.zoom_percent_min if request.zoom_percent_min is not None else zoom_min
        new_max = request.zoom_percent_max if request.zoom_percent_max is not None else zoom_max
        if new_min < zoom_min or new_max > zoom_max or new_min > new_max:
            raise ValueError("Zoom bounds must narrow within the base range")
        zoom_min, zoom_max = new_min, new_max

    # If viewport action remains but ranges were cleared somehow, drop the action.
    if ActionType.VIEWPORT_CONFIGURE in actions and (
        vw_min is None or vw_max is None
    ):
        actions.discard(ActionType.VIEWPORT_CONFIGURE)

    semantic = base.semantic_observation and bool(
        actions
        & {
            ActionType.OBSERVE_SEMANTIC,
            ActionType.OBSERVE_ARIA_SNAPSHOT,
            ActionType.OBSERVE_FOCUS_STATE,
        }
    )

    candidate = CapabilitySet(
        allowed_actions=frozenset(actions),
        allowed_keys=frozenset(keys),
        max_text_entry_length=max_text,
        viewport_width_min=vw_min,
        viewport_width_max=vw_max,
        zoom_percent_min=zoom_min,
        zoom_percent_max=zoom_max,
        pointer_permitted=pointer,
        programmatic_dom_shortcuts=dom_shortcuts,
        visual_only_observation=visual,
        semantic_observation=semantic,
    )
    if not capabilities_are_subset(candidate, base):
        raise ValueError("Custom capabilities escalate beyond the base profile")
    return candidate


def validate_profile_invariants(profile: PersonaProfile) -> None:
    """Reject inconsistent or escalating profiles."""
    base = get_builtin(profile.base_profile_id.value)
    if base is None:
        raise ValueError("Unsupported base_profile_id")
    if profile.provenance == Provenance.BUILT_IN:
        if profile.id not in BUILTIN_PROFILES:
            raise ValueError("Unknown built-in persona id")
        if not _capabilities_match_reviewed_base(profile):
            raise ValueError("Built-in capabilities differ from the reviewed profile")
        return
    if not capabilities_are_subset(profile.capabilities, base.capabilities):
        raise ValueError(
            "Profile capabilities escalate beyond the supported base profile"
        )
    if profile.base_profile_id not in BaseProfileId:
        raise ValueError("Invalid base profile")


def evaluate_raw(
    persona: PersonaProfile,
    action_name: str,
    **params,
) -> PolicyDecision:
    """Validate entry point usable by a future runner before every action.

    Unknown kwargs and wrong types fail closed. Irrelevant params for the
    chosen action are rejected by evaluate_action.
    """
    if not isinstance(action_name, str):
        return _deny(
            persona,
            str(action_name),
            REASON_UNKNOWN_ACTION,
            "Action name must be a string",
        )
    unknown = set(params) - _RAW_KNOWN_PARAMS
    if unknown:
        return _deny(
            persona,
            action_name,
            REASON_INVALID_PARAMETERS,
            f"Unknown parameters: {', '.join(sorted(unknown))}",
        )
    try:
        action = ActionType(action_name)
    except ValueError:
        return _deny(
            persona,
            action_name,
            REASON_UNKNOWN_ACTION,
            "Unknown action type is denied (fail closed)",
        )

    # Strict type checks before constructing ProposedAction (no coercion).
    if "key" in params and params["key"] is not None:
        if not isinstance(params["key"], (str, AllowedKey)):
            return _deny(
                persona,
                action,
                REASON_INVALID_PARAMETERS,
                "key must be a string enum value",
            )
    if "text" in params and not isinstance(params["text"], str):
        return _deny(
            persona,
            action,
            REASON_INVALID_PARAMETERS,
            "text must be a string",
        )
    for numeric_name in ("viewport_width", "zoom_percent", "scroll_delta_y"):
        if numeric_name in params and params[numeric_name] is not None:
            if not _is_strict_int(params[numeric_name]):
                return _deny(
                    persona,
                    action,
                    REASON_INVALID_PARAMETERS,
                    f"{numeric_name} must be an integer (no bool/string coercion)",
                )

    try:
        key = AllowedKey(params["key"]) if params.get("key") is not None else None
    except ValueError:
        return _deny(
            persona,
            action,
            REASON_KEY_NOT_ALLOWED,
            "Unknown key is denied (fail closed)",
        )
    # Pass only what the caller supplied so defaults are never "present".
    supplied = {
        name: value
        for name, value in params.items()
        if name != "key" and value is not None
    }
    if key is not None:
        supplied["key"] = key
    try:
        proposal = ProposedAction(action=action, **supplied)
    except Exception as exc:  # noqa: BLE001 — convert validation to deny
        return _deny(
            persona,
            action,
            REASON_INVALID_PARAMETERS,
            f"Invalid action parameters: {exc}",
        )
    return evaluate_action(persona, proposal)
