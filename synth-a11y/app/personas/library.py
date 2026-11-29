"""Persona library: built-ins, custom/generated persistence, selection helpers."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from uuid import uuid4

from .. import database
from .builtins import BUILTIN_PROFILES, get_builtin, list_builtins
from .policy import apply_custom_narrowing, validate_profile_invariants
from .schema import (
    CustomPersonaRequest,
    PersonaProfile,
    Provenance,
    ReviewStatus,
)

_ID_SAFE = re.compile(r"^[a-z0-9_-]{1,64}$")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def list_builtin_summaries() -> list[dict]:
    """GET /api/personas compatible list (built-ins only, additive fields)."""
    return [profile.to_public_summary() for profile in list_builtins()]


def list_library(include_discarded: bool = False) -> list[dict]:
    """Built-ins plus persisted custom/generated profiles."""
    items = list_builtin_summaries()
    for profile in database.list_persona_profiles(include_discarded=include_discarded):
        items.append(profile.to_public_summary())
    return items


def get_persona(persona_id: str) -> PersonaProfile | None:
    if persona_id in BUILTIN_PROFILES:
        return BUILTIN_PROFILES[persona_id]
    return database.get_persona_profile(persona_id)


def get_persona_detail(persona_id: str) -> dict | None:
    profile = get_persona(persona_id)
    if profile is None:
        return None
    detail = profile.to_public_summary()
    detail["policy_note"] = (
        "Capability permissions are necessary but not sufficient. A future "
        "runner must call the policy evaluator and Scope Guard before every "
        "observation or action. Generic scans are not persona-constrained runs."
    )
    return detail


def create_custom_persona(request: CustomPersonaRequest) -> PersonaProfile:
    base = get_builtin(request.base_profile_id.value)
    if base is None:
        raise ValueError("Unsupported base profile")
    capabilities = apply_custom_narrowing(request)
    stamp = _now()
    profile = PersonaProfile(
        id=f"custom_{uuid4().hex[:12]}",
        display_name=request.display_name.strip(),
        base_profile_id=request.base_profile_id,
        provenance=Provenance.USER_CONFIGURED,
        review_status=ReviewStatus.ACTIVE,
        needs=(request.needs.strip() or base.needs)[:500],
        method=(request.method.strip() or base.method)[:800],
        limitations=(request.limitations.strip() or base.limitations)[:800],
        capabilities=capabilities,
        created_at=stamp,
        updated_at=stamp,
    )
    validate_profile_invariants(profile)
    database.save_persona_profile(profile)
    return profile


def save_generated_draft(profile: PersonaProfile) -> PersonaProfile:
    if profile.provenance != Provenance.AI_GENERATED:
        raise ValueError("Only AI-generated profiles can be saved as drafts via this path")
    if profile.review_status != ReviewStatus.DRAFT:
        raise ValueError("Generated profiles must start as drafts")
    if profile.id in BUILTIN_PROFILES:
        raise ValueError("Cannot overwrite a built-in persona")
    validate_profile_invariants(profile)
    database.save_persona_profile(profile)
    return profile


def accept_persona(persona_id: str) -> PersonaProfile:
    if persona_id in BUILTIN_PROFILES:
        raise ValueError("Built-in personas are immutable and already active")
    profile = database.get_persona_profile(persona_id)
    if profile is None:
        raise ValueError("Persona not found")
    if profile.review_status == ReviewStatus.DISCARDED:
        raise ValueError("Discarded personas cannot be accepted")
    if profile.review_status == ReviewStatus.ACTIVE:
        return profile
    validate_profile_invariants(profile)
    updated = profile.model_copy(
        update={"review_status": ReviewStatus.ACTIVE, "updated_at": _now()}
    )
    database.save_persona_profile(updated)
    return updated


def discard_persona(persona_id: str) -> PersonaProfile:
    if persona_id in BUILTIN_PROFILES:
        raise ValueError("Built-in personas cannot be discarded")
    profile = database.get_persona_profile(persona_id)
    if profile is None:
        raise ValueError("Persona not found")
    updated = profile.model_copy(
        update={"review_status": ReviewStatus.DISCARDED, "updated_at": _now()}
    )
    database.save_persona_profile(updated)
    return updated


def resolve_selected_personas(persona_ids: list[str] | None) -> list[PersonaProfile]:
    """Resolve deliberate selections. Empty/None means no selection (default scan)."""
    if not persona_ids:
        return []
    if len(persona_ids) > 5:
        raise ValueError("At most 5 personas may be selected")
    resolved: list[PersonaProfile] = []
    seen: set[str] = set()
    for raw_id in persona_ids:
        persona_id = (raw_id or "").strip()
        if not persona_id or not _ID_SAFE.match(persona_id):
            raise ValueError(f"Invalid persona id: {raw_id!r}")
        if persona_id in seen:
            continue
        seen.add(persona_id)
        profile = get_persona(persona_id)
        if profile is None:
            raise ValueError(f"Unknown persona id: {persona_id}")
        if not profile.is_usable():
            raise ValueError(
                f"Persona '{persona_id}' is not active (status={profile.review_status.value})"
            )
        resolved.append(profile)
    return resolved


def selection_metadata(profiles: list[PersonaProfile]) -> dict | None:
    """Immutable snapshot metadata for a scan. None when no selection."""
    if not profiles:
        return None
    return {
        "selected_persona_ids": [p.id for p in profiles],
        "snapshots": [p.to_snapshot() for p in profiles],
        "governs_execution": False,
        "note": (
            "Persona selection is recorded as configuration metadata only. "
            "A generic scan is not a persona-constrained task run. "
            "Checkpoint 5 deterministic task runs (POST /api/task-runs) invoke the policy "
            "evaluator on every action."
        ),
    }


def export_profile_json(profile: PersonaProfile) -> str:
    return json.dumps(profile.model_dump(mode="json"), indent=2)
