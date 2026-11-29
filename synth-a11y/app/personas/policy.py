"""Centralized pure policy evaluator for persona actions and observations.

A persona permission is necessary but never sufficient: future Scope Guard
(Checkpoint 5/6) must also authorize every browser action. This module is
independent of Playwright and AI providers.
"""
from __future__ import annotations

from .builtins import BUILTIN_PROFILES, get_builtin
from .schema import (
    DOM_SHORTCUT_ACTIONS,
    POINTER_ACTIONS,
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

    # Defense in depth: stored/custom profiles must never exceed their base.
    if persona.provenance != Provenance.BUILT_IN:
        base = get_builtin(persona.base_profile_id.value)
        if base is None or not capabilities_are_subset(
            persona.capabilities, base.capabilities
        ):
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

    if action == ActionType.KEY_PRESS:
        return _evaluate_key_press(persona, proposal)
    if action == ActionType.TEXT_ENTRY:
        return _evaluate_text_entry(persona, proposal)
    if action == ActionType.VIEWPORT_CONFIGURE:
        return _evaluate_viewport(persona, proposal)
    if action == ActionType.SCROLL:
        return _evaluate_scroll(persona, proposal)

    # Observations and other permitted actions with no extra params.
    if _has_unexpected_action_params(action, proposal):
        return _deny(
            persona,
            action,
            REASON_INVALID_PARAMETERS,
            "Unexpected parameters for this action type",
        )
    return _allow(persona, action)


def _evaluate_key_press(
    persona: PersonaProfile, proposal: ProposedAction
) -> PolicyDecision:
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
    if proposal.text or proposal.viewport_width is not None or proposal.zoom_percent is not None:
        return _deny(
            persona,
            ActionType.KEY_PRESS,
            REASON_INVALID_PARAMETERS,
            "key_press does not accept text or viewport parameters",
        )
    return _allow(persona, ActionType.KEY_PRESS)


def _evaluate_text_entry(
    persona: PersonaProfile, proposal: ProposedAction
) -> PolicyDecision:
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
    if proposal.key is not None or proposal.viewport_width is not None:
        return _deny(
            persona,
            ActionType.TEXT_ENTRY,
            REASON_INVALID_PARAMETERS,
            "text_entry does not accept key or viewport_width parameters",
        )
    return _allow(persona, ActionType.TEXT_ENTRY)


def _evaluate_viewport(
    persona: PersonaProfile, proposal: ProposedAction
) -> PolicyDecision:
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
    if proposal.key is not None or proposal.text:
        return _deny(
            persona,
            ActionType.VIEWPORT_CONFIGURE,
            REASON_INVALID_PARAMETERS,
            "viewport_configure does not accept key or text parameters",
        )
    return _allow(persona, ActionType.VIEWPORT_CONFIGURE)


def _evaluate_scroll(
    persona: PersonaProfile, proposal: ProposedAction
) -> PolicyDecision:
    if proposal.key is not None or proposal.text or proposal.viewport_width is not None:
        return _deny(
            persona,
            ActionType.SCROLL,
            REASON_INVALID_PARAMETERS,
            "scroll only accepts scroll_delta_y",
        )
    return _allow(persona, ActionType.SCROLL)


def _has_unexpected_action_params(
    action: ActionType, proposal: ProposedAction
) -> bool:
    if action in {
        ActionType.OBSERVE_SEMANTIC,
        ActionType.OBSERVE_ARIA_SNAPSHOT,
        ActionType.OBSERVE_FOCUS_STATE,
        ActionType.OBSERVE_VISUAL_LAYOUT,
        ActionType.OBSERVE_SCREENSHOT,
        ActionType.POINTER_CLICK,
        ActionType.POINTER_HOVER,
        ActionType.DOM_FOCUS,
        ActionType.DOM_CLICK,
    }:
        return bool(
            proposal.key is not None
            or proposal.text
            or proposal.viewport_width is not None
            or proposal.zoom_percent is not None
            or proposal.scroll_delta_y
        )
    return False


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
    """Validate entry point usable by a future runner before every action."""
    try:
        action = ActionType(action_name)
    except ValueError:
        return _deny(
            persona,
            action_name,
            REASON_UNKNOWN_ACTION,
            "Unknown action type is denied (fail closed)",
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
    try:
        proposal = ProposedAction(
            action=action,
            key=key,
            text=params.get("text", ""),
            viewport_width=params.get("viewport_width"),
            zoom_percent=params.get("zoom_percent"),
            scroll_delta_y=params.get("scroll_delta_y", 0),
        )
    except Exception as exc:  # noqa: BLE001 — convert validation to deny
        return _deny(
            persona,
            action,
            REASON_INVALID_PARAMETERS,
            f"Invalid action parameters: {exc}",
        )
    return evaluate_action(persona, proposal)
