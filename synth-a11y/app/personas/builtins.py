"""Built-in capability profiles. Identifiers are stable across Checkpoint 4.

These are conservative testing approximations. They do not claim real diagnoses,
assistive-technology behavior, or equivalence to a person's lived experience.
"""
from __future__ import annotations

from .schema import (
    ActionType,
    AllowedKey,
    BaseProfileId,
    CapabilitySet,
    PersonaProfile,
    Provenance,
    ReviewStatus,
)

KEYBOARD_KEYS = frozenset(
    {
        AllowedKey.TAB,
        AllowedKey.SHIFT_TAB,
        AllowedKey.ENTER,
        AllowedKey.SPACE,
        AllowedKey.ESCAPE,
        AllowedKey.ARROW_UP,
        AllowedKey.ARROW_DOWN,
        AllowedKey.ARROW_LEFT,
        AllowedKey.ARROW_RIGHT,
        AllowedKey.HOME,
        AllowedKey.END,
    }
)

KEYBOARD_ACTIONS = frozenset(
    {
        ActionType.KEY_PRESS,
        ActionType.TEXT_ENTRY,
        ActionType.SCROLL,
        ActionType.OBSERVE_FOCUS_STATE,
        ActionType.OBSERVE_SEMANTIC,
        ActionType.OBSERVE_ARIA_SNAPSHOT,
    }
)

SCREEN_READER_ACTIONS = frozenset(
    {
        ActionType.KEY_PRESS,
        ActionType.TEXT_ENTRY,
        ActionType.SCROLL,
        ActionType.OBSERVE_SEMANTIC,
        ActionType.OBSERVE_ARIA_SNAPSHOT,
        ActionType.OBSERVE_FOCUS_STATE,
    }
)

LOW_VISION_ACTIONS = frozenset(
    {
        ActionType.KEY_PRESS,
        ActionType.TEXT_ENTRY,
        ActionType.SCROLL,
        ActionType.VIEWPORT_CONFIGURE,
        ActionType.OBSERVE_VISUAL_LAYOUT,
        ActionType.OBSERVE_SCREENSHOT,
        ActionType.OBSERVE_FOCUS_STATE,
        ActionType.OBSERVE_SEMANTIC,
        ActionType.OBSERVE_ARIA_SNAPSHOT,
        ActionType.POINTER_CLICK,
        ActionType.POINTER_HOVER,
    }
)


def _keyboard_capabilities() -> CapabilitySet:
    return CapabilitySet(
        allowed_actions=KEYBOARD_ACTIONS,
        allowed_keys=KEYBOARD_KEYS,
        max_text_entry_length=120,
        pointer_permitted=False,
        programmatic_dom_shortcuts=False,
        visual_only_observation=False,
        semantic_observation=True,
    )


def _screen_reader_capabilities() -> CapabilitySet:
    return CapabilitySet(
        allowed_actions=SCREEN_READER_ACTIONS,
        allowed_keys=KEYBOARD_KEYS,
        max_text_entry_length=120,
        pointer_permitted=False,
        programmatic_dom_shortcuts=False,
        visual_only_observation=False,
        semantic_observation=True,
    )


def _low_vision_capabilities() -> CapabilitySet:
    return CapabilitySet(
        allowed_actions=LOW_VISION_ACTIONS,
        allowed_keys=KEYBOARD_KEYS,
        max_text_entry_length=120,
        viewport_width_min=320,
        viewport_width_max=1280,
        zoom_percent_min=100,
        zoom_percent_max=200,
        pointer_permitted=True,
        programmatic_dom_shortcuts=False,
        visual_only_observation=True,
        semantic_observation=True,
    )


def build_builtin_profiles() -> dict[str, PersonaProfile]:
    """Return immutable built-in profiles keyed by stable id."""
    profiles = [
        PersonaProfile(
            id=BaseProfileId.KEYBOARD.value,
            display_name="Keyboard-only navigation",
            base_profile_id=BaseProfileId.KEYBOARD,
            provenance=Provenance.BUILT_IN,
            review_status=ReviewStatus.ACTIVE,
            needs=(
                "Tab/Shift+Tab focus, semantic controls and keyboard-reachable "
                "destinations"
            ),
            method=(
                "Playwright presses Tab/Shift+Tab, records focus order and "
                "visible-focus hints, and runs bounded Enter activation only on "
                "controlled fixtures."
            ),
            limitations=(
                "Keyboard capability does not imply full task completion. Pointer "
                "actions and programmatic DOM focus/click shortcuts are denied. "
                "Not a claim about any individual's motor ability."
            ),
            capabilities=_keyboard_capabilities(),
        ),
        PersonaProfile(
            id=BaseProfileId.SCREEN_READER.value,
            display_name="Screen-reader compatibility",
            base_profile_id=BaseProfileId.SCREEN_READER,
            provenance=Provenance.BUILT_IN,
            review_status=ReviewStatus.ACTIVE,
            needs=(
                "Meaningful names, form labels, headings and document language"
            ),
            method=(
                "Legacy DOM heuristics plus axe-core rules and Playwright "
                "aria_snapshot. Interaction defaults to keyboard. Not an actual "
                "screen reader."
            ),
            limitations=(
                "Consumes role/name/state semantics rather than raw visual-only "
                "information. Does not run NVDA, JAWS, VoiceOver, or Narrator. "
                "Visual-only observations are denied for this profile."
            ),
            capabilities=_screen_reader_capabilities(),
        ),
        PersonaProfile(
            id=BaseProfileId.LOW_VISION.value,
            display_name="Low vision and reflow",
            base_profile_id=BaseProfileId.LOW_VISION,
            provenance=Provenance.BUILT_IN,
            review_status=ReviewStatus.ACTIVE,
            needs=(
                "Readable and reflowing content at narrow equivalent viewport"
            ),
            method=(
                "Checks horizontal overflow at 640px (historical) and 320 CSS px "
                "(WCAG 1.4.10-relevant heuristic). Not a full low-vision simulation."
            ),
            limitations=(
                "Viewport width and zoom ranges are labeled approximations for "
                "reflow/zoom probes. They are not equivalent to a real user's "
                "vision, OS zoom, magnification software, or display settings."
            ),
            capabilities=_low_vision_capabilities(),
        ),
    ]
    return {profile.id: profile for profile in profiles}


BUILTIN_PROFILES = build_builtin_profiles()


def get_builtin(profile_id: str) -> PersonaProfile | None:
    return BUILTIN_PROFILES.get(profile_id)


def list_builtins() -> list[PersonaProfile]:
    return [
        BUILTIN_PROFILES[BaseProfileId.KEYBOARD.value],
        BUILTIN_PROFILES[BaseProfileId.SCREEN_READER.value],
        BUILTIN_PROFILES[BaseProfileId.LOW_VISION.value],
    ]
