"""Persona library (Checkpoint 4): structured profiles + policy contract.

Built-in identifiers keyboard, screen_reader, and low_vision remain stable.
PERSONAS keeps the legacy list shape (id/name/needs/method) for older consumers.
"""
from .builtins import BUILTIN_PROFILES, get_builtin, list_builtins
from .library import (
    accept_persona,
    create_custom_persona,
    discard_persona,
    get_persona,
    get_persona_detail,
    list_builtin_summaries,
    list_library,
    resolve_selected_personas,
    selection_metadata,
)
from .policy import evaluate_action, evaluate_raw
from .schema import PersonaProfile, ProposedAction

# Legacy-compatible summaries used by reports and GET /api/personas consumers.
PERSONAS = [
    {
        "id": profile.id,
        "name": profile.name,
        "needs": profile.needs,
        "method": profile.method,
    }
    for profile in list_builtins()
]

__all__ = [
    "BUILTIN_PROFILES",
    "PERSONAS",
    "PersonaProfile",
    "ProposedAction",
    "accept_persona",
    "create_custom_persona",
    "discard_persona",
    "evaluate_action",
    "evaluate_raw",
    "get_builtin",
    "get_persona",
    "get_persona_detail",
    "list_builtin_summaries",
    "list_builtins",
    "list_library",
    "resolve_selected_personas",
    "selection_metadata",
]
