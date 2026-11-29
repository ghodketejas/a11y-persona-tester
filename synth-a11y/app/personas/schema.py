"""Structured persona schemas and finite action vocabulary (Checkpoint 4).

Explanatory text (needs/method/limitations) is separate from machine-enforced
capabilities. Profiles are testing approximations — not real people, diagnoses,
or assistive-technology substitutes.
"""
from __future__ import annotations

from enum import Enum
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    field_validator,
    model_validator,
)

PERSONA_SCHEMA_VERSION: Literal["1.0"] = "1.0"
MAX_DISPLAY_NAME = 120
MAX_NEEDS = 500
MAX_METHOD = 800
MAX_LIMITATIONS = 800
MAX_TEXT_ENTRY = 200
MAX_VIEWPORT_WIDTH = 2560
MIN_VIEWPORT_WIDTH = 320
MAX_ZOOM_PERCENT = 400
MIN_ZOOM_PERCENT = 100
MAX_PERSONA_ID_LEN = 64


class Provenance(str, Enum):
    BUILT_IN = "built_in"
    USER_CONFIGURED = "user_configured"
    AI_GENERATED = "ai_generated"


class ReviewStatus(str, Enum):
    ACTIVE = "active"
    DRAFT = "draft"
    DISCARDED = "discarded"


class BaseProfileId(str, Enum):
    KEYBOARD = "keyboard"
    SCREEN_READER = "screen_reader"
    LOW_VISION = "low_vision"


class ActionType(str, Enum):
    """Finite vocabulary for future persona-agent runs (Checkpoint 5+).

    Observation types are distinct from interaction actions. Semantic selection
    is not a DOM click or programmatic focus. Unknown actions fail closed.
    """

    KEY_PRESS = "key_press"
    TEXT_ENTRY = "text_entry"
    SCROLL = "scroll"
    VIEWPORT_CONFIGURE = "viewport_configure"
    POINTER_CLICK = "pointer_click"
    POINTER_HOVER = "pointer_hover"
    DOM_FOCUS = "dom_focus"
    DOM_CLICK = "dom_click"
    OBSERVE_SEMANTIC = "observe_semantic"
    OBSERVE_ARIA_SNAPSHOT = "observe_aria_snapshot"
    OBSERVE_FOCUS_STATE = "observe_focus_state"
    OBSERVE_VISUAL_LAYOUT = "observe_visual_layout"
    OBSERVE_SCREENSHOT = "observe_screenshot"


class AllowedKey(str, Enum):
    TAB = "Tab"
    SHIFT_TAB = "Shift+Tab"
    ENTER = "Enter"
    SPACE = "Space"
    ESCAPE = "Escape"
    ARROW_UP = "ArrowUp"
    ARROW_DOWN = "ArrowDown"
    ARROW_LEFT = "ArrowLeft"
    ARROW_RIGHT = "ArrowRight"
    HOME = "Home"
    END = "End"


INTERACTION_ACTIONS = frozenset(
    {
        ActionType.KEY_PRESS,
        ActionType.TEXT_ENTRY,
        ActionType.SCROLL,
        ActionType.VIEWPORT_CONFIGURE,
        ActionType.POINTER_CLICK,
        ActionType.POINTER_HOVER,
        ActionType.DOM_FOCUS,
        ActionType.DOM_CLICK,
    }
)
OBSERVATION_ACTIONS = frozenset(
    {
        ActionType.OBSERVE_SEMANTIC,
        ActionType.OBSERVE_ARIA_SNAPSHOT,
        ActionType.OBSERVE_FOCUS_STATE,
        ActionType.OBSERVE_VISUAL_LAYOUT,
        ActionType.OBSERVE_SCREENSHOT,
    }
)
POINTER_ACTIONS = frozenset({ActionType.POINTER_CLICK, ActionType.POINTER_HOVER})
DOM_SHORTCUT_ACTIONS = frozenset({ActionType.DOM_FOCUS, ActionType.DOM_CLICK})
VISUAL_OBSERVATIONS = frozenset(
    {ActionType.OBSERVE_VISUAL_LAYOUT, ActionType.OBSERVE_SCREENSHOT}
)
SEMANTIC_OBSERVATIONS = frozenset(
    {
        ActionType.OBSERVE_SEMANTIC,
        ActionType.OBSERVE_ARIA_SNAPSHOT,
        ActionType.OBSERVE_FOCUS_STATE,
    }
)

# Non-default parameters permitted for each action (shared by policy + API).
ACTION_PARAM_ALLOWLIST: dict[ActionType, frozenset[str]] = {
    ActionType.KEY_PRESS: frozenset({"key"}),
    ActionType.TEXT_ENTRY: frozenset({"text"}),
    ActionType.VIEWPORT_CONFIGURE: frozenset({"viewport_width", "zoom_percent"}),
    ActionType.SCROLL: frozenset({"scroll_delta_y"}),
    ActionType.POINTER_CLICK: frozenset(),
    ActionType.POINTER_HOVER: frozenset(),
    ActionType.DOM_FOCUS: frozenset(),
    ActionType.DOM_CLICK: frozenset(),
    ActionType.OBSERVE_SEMANTIC: frozenset(),
    ActionType.OBSERVE_ARIA_SNAPSHOT: frozenset(),
    ActionType.OBSERVE_FOCUS_STATE: frozenset(),
    ActionType.OBSERVE_VISUAL_LAYOUT: frozenset(),
    ActionType.OBSERVE_SCREENSHOT: frozenset(),
}


_PARAMETER_FIELDS = frozenset(
    {"key", "text", "viewport_width", "zoom_percent", "scroll_delta_y"}
)


class CapabilitySet(BaseModel):
    """Machine-readable, bounded capability restrictions."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    allowed_actions: frozenset[ActionType]
    allowed_keys: frozenset[AllowedKey] = Field(default_factory=frozenset)
    max_text_entry_length: Annotated[int, Field(ge=0, le=MAX_TEXT_ENTRY)] = 0
    viewport_width_min: Annotated[int, Field(ge=MIN_VIEWPORT_WIDTH, le=MAX_VIEWPORT_WIDTH)] | None = None
    viewport_width_max: Annotated[int, Field(ge=MIN_VIEWPORT_WIDTH, le=MAX_VIEWPORT_WIDTH)] | None = None
    zoom_percent_min: Annotated[int, Field(ge=MIN_ZOOM_PERCENT, le=MAX_ZOOM_PERCENT)] | None = None
    zoom_percent_max: Annotated[int, Field(ge=MIN_ZOOM_PERCENT, le=MAX_ZOOM_PERCENT)] | None = None
    pointer_permitted: bool = False
    programmatic_dom_shortcuts: bool = False
    visual_only_observation: bool = False
    semantic_observation: bool = True

    @model_validator(mode="after")
    def _validate_ranges(self) -> CapabilitySet:
        if (
            self.viewport_width_min is not None
            and self.viewport_width_max is not None
            and self.viewport_width_min > self.viewport_width_max
        ):
            raise ValueError("viewport_width_min cannot exceed viewport_width_max")
        if (
            self.zoom_percent_min is not None
            and self.zoom_percent_max is not None
            and self.zoom_percent_min > self.zoom_percent_max
        ):
            raise ValueError("zoom_percent_min cannot exceed zoom_percent_max")
        if self.pointer_permitted and not (POINTER_ACTIONS & self.allowed_actions):
            raise ValueError("pointer_permitted requires at least one pointer action")
        if not self.pointer_permitted and POINTER_ACTIONS & self.allowed_actions:
            raise ValueError("pointer actions require pointer_permitted=True")
        if self.programmatic_dom_shortcuts and not (
            DOM_SHORTCUT_ACTIONS & self.allowed_actions
        ):
            raise ValueError(
                "programmatic_dom_shortcuts requires DOM focus/click actions"
            )
        if (
            not self.programmatic_dom_shortcuts
            and DOM_SHORTCUT_ACTIONS & self.allowed_actions
        ):
            raise ValueError(
                "DOM shortcut actions require programmatic_dom_shortcuts=True"
            )
        if self.visual_only_observation and not (
            VISUAL_OBSERVATIONS & self.allowed_actions
        ):
            raise ValueError(
                "visual_only_observation requires a visual observation action"
            )
        if (
            not self.visual_only_observation
            and VISUAL_OBSERVATIONS & self.allowed_actions
        ):
            raise ValueError(
                "visual observation actions require visual_only_observation=True"
            )
        has_semantic_action = bool(SEMANTIC_OBSERVATIONS & self.allowed_actions)
        if self.semantic_observation and not has_semantic_action:
            raise ValueError(
                "semantic_observation requires at least one semantic observation"
            )
        if not self.semantic_observation and has_semantic_action:
            raise ValueError(
                "semantic observation actions require semantic_observation=True"
            )
        return self


class PersonaProfile(BaseModel):
    """Validated persona profile used by the policy evaluator and library."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"] = PERSONA_SCHEMA_VERSION
    id: Annotated[str, Field(min_length=1, max_length=MAX_PERSONA_ID_LEN)]
    display_name: Annotated[str, Field(min_length=1, max_length=MAX_DISPLAY_NAME)]
    base_profile_id: BaseProfileId
    provenance: Provenance
    review_status: ReviewStatus
    needs: Annotated[str, Field(min_length=1, max_length=MAX_NEEDS)]
    method: Annotated[str, Field(min_length=1, max_length=MAX_METHOD)]
    limitations: Annotated[str, Field(min_length=1, max_length=MAX_LIMITATIONS)]
    capabilities: CapabilitySet
    created_at: str | None = None
    updated_at: str | None = None

    @field_validator("id")
    @classmethod
    def _validate_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("id must be non-empty")
        allowed = set("abcdefghijklmnopqrstuvwxyz0123456789_-")
        if any(ch not in allowed for ch in cleaned):
            raise ValueError(
                "id may only contain lowercase letters, digits, underscore, hyphen"
            )
        return cleaned

    @property
    def name(self) -> str:
        """Backward-compatible display name used by older API consumers."""
        return self.display_name

    def is_usable(self) -> bool:
        return self.review_status == ReviewStatus.ACTIVE

    def to_public_summary(self) -> dict[str, Any]:
        """Legacy-compatible summary plus additive Checkpoint 4 fields."""
        return {
            "id": self.id,
            "name": self.display_name,
            "needs": self.needs,
            "method": self.method,
            "display_name": self.display_name,
            "base_profile_id": self.base_profile_id.value,
            "provenance": self.provenance.value,
            "review_status": self.review_status.value,
            "limitations": self.limitations,
            "schema_version": self.schema_version,
            "capabilities": self.capabilities.model_dump(mode="json"),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    def to_snapshot(self) -> dict[str, Any]:
        """Immutable configuration metadata for association with a scan report."""
        return {
            "schema_version": self.schema_version,
            "id": self.id,
            "display_name": self.display_name,
            "base_profile_id": self.base_profile_id.value,
            "provenance": self.provenance.value,
            "review_status": self.review_status.value,
            "capabilities": self.capabilities.model_dump(mode="json"),
            "limitations": self.limitations,
            "note": (
                "Configuration metadata only. Generic scans are not persona-constrained "
                "task runs until Checkpoint 5 invokes the policy gate on every action."
            ),
        }


class ProposedAction(BaseModel):
    """Typed proposal evaluated by the centralized policy module.

    Strict mode rejects implicit coercions (e.g. \"320\" → int, True → int).
    Frozen so a validated proposal cannot be mutated before it is evaluated.
    Parameters that were explicitly supplied (``model_fields_set``) count as
    present even when they equal a default value, so irrelevant defaults such
    as ``scroll_delta_y=0`` on ``key_press`` are rejected.
    """

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    action: ActionType
    key: AllowedKey | None = None
    text: Annotated[str, Field(max_length=MAX_TEXT_ENTRY)] = ""
    viewport_width: Annotated[
        int | None, Field(default=None, ge=MIN_VIEWPORT_WIDTH, le=MAX_VIEWPORT_WIDTH)
    ] = None
    zoom_percent: Annotated[
        int | None, Field(default=None, ge=MIN_ZOOM_PERCENT, le=MAX_ZOOM_PERCENT)
    ] = None
    scroll_delta_y: Annotated[int, Field(ge=-2000, le=2000)] = 0


class PolicyDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    allowed: bool
    reason_code: str
    message: str
    action: str
    persona_id: str


class CustomPersonaRequest(BaseModel):
    """Create a user-configured profile by narrowing a supported base."""

    model_config = ConfigDict(extra="forbid")

    base_profile_id: BaseProfileId
    display_name: Annotated[str, Field(min_length=1, max_length=MAX_DISPLAY_NAME)]
    needs: Annotated[str, Field(default="", max_length=MAX_NEEDS)] = ""
    method: Annotated[str, Field(default="", max_length=MAX_METHOD)] = ""
    limitations: Annotated[str, Field(default="", max_length=MAX_LIMITATIONS)] = ""
    # Optional narrowings (cannot escalate beyond base)
    remove_actions: list[ActionType] = Field(default_factory=list, max_length=32)
    remove_keys: list[AllowedKey] = Field(default_factory=list, max_length=16)
    max_text_entry_length: Annotated[
        int | None, Field(default=None, ge=0, le=MAX_TEXT_ENTRY)
    ] = None
    viewport_width_min: Annotated[
        int | None, Field(default=None, ge=MIN_VIEWPORT_WIDTH, le=MAX_VIEWPORT_WIDTH)
    ] = None
    viewport_width_max: Annotated[
        int | None, Field(default=None, ge=MIN_VIEWPORT_WIDTH, le=MAX_VIEWPORT_WIDTH)
    ] = None
    zoom_percent_min: Annotated[
        int | None, Field(default=None, ge=MIN_ZOOM_PERCENT, le=MAX_ZOOM_PERCENT)
    ] = None
    zoom_percent_max: Annotated[
        int | None, Field(default=None, ge=MIN_ZOOM_PERCENT, le=MAX_ZOOM_PERCENT)
    ] = None
    disable_pointer: bool = False
    disable_dom_shortcuts: bool = False
    disable_visual_observation: bool = False


class GeneratePersonaRequest(BaseModel):
    """Bounded, opt-in AI draft request. Output is never auto-activated."""

    model_config = ConfigDict(extra="forbid")

    base_profile_id: BaseProfileId
    requirements: Annotated[str, Field(min_length=1, max_length=400)]
    display_name_hint: Annotated[str, Field(default="", max_length=MAX_DISPLAY_NAME)] = ""


class PolicyEvaluateRequest(BaseModel):
    """API body for policy checks.

    Enum fields still accept JSON string values (``\"key_press\"``, ``\"Tab\"``).
    Numeric fields use StrictInt so strings/bools are not coerced.
    """

    model_config = ConfigDict(extra="forbid")

    persona_id: Annotated[str, Field(min_length=1, max_length=MAX_PERSONA_ID_LEN)]
    action: ActionType
    key: AllowedKey | None = None
    text: Annotated[str, Field(max_length=MAX_TEXT_ENTRY)] = ""
    viewport_width: Annotated[
        StrictInt | None,
        Field(default=None, ge=MIN_VIEWPORT_WIDTH, le=MAX_VIEWPORT_WIDTH),
    ] = None
    zoom_percent: Annotated[
        StrictInt | None,
        Field(default=None, ge=MIN_ZOOM_PERCENT, le=MAX_ZOOM_PERCENT),
    ] = None
    scroll_delta_y: Annotated[StrictInt, Field(ge=-2000, le=2000)] = 0

    def explicit_parameters(self) -> dict[str, Any]:
        """Parameters the client explicitly supplied (non-null), by name."""
        return {
            name: getattr(self, name)
            for name in self.model_fields_set
            if name in _PARAMETER_FIELDS and getattr(self, name) is not None
        }

    @model_validator(mode="after")
    def _reject_irrelevant_parameters(self) -> PolicyEvaluateRequest:
        present = set(self.explicit_parameters())
        allowed = ACTION_PARAM_ALLOWLIST.get(self.action, frozenset())
        irrelevant = sorted(present - allowed)
        if irrelevant:
            raise ValueError(
                f"Unexpected parameters for {self.action.value}: "
                + ", ".join(irrelevant)
            )
        return self
