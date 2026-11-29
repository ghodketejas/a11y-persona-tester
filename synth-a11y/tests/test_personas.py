"""Checkpoint 4 — persona library, policy evaluator, and AI draft generation."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.main import app
from app.personas.builtins import BUILTIN_PROFILES, get_builtin, list_builtins
from app.personas.generate import (
    STATUS_GENERATED,
    STATUS_NOT_CONFIGURED,
    STATUS_REJECTED,
    STATUS_UNAVAILABLE,
    _coerce_draft_from_model,
    generate_persona_draft,
)
from app.personas.library import (
    accept_persona,
    discard_persona,
    resolve_selected_personas,
    selection_metadata,
)
from app.personas.generate import GenerationError
from app.personas.policy import (
    REASON_ALLOWED,
    REASON_ACTION_NOT_PERMITTED,
    REASON_CAPABILITY_ESCALATION,
    REASON_DOM_SHORTCUT_FORBIDDEN,
    REASON_DRAFT_NOT_ACCEPTED,
    REASON_INVALID_PARAMETERS,
    REASON_KEY_NOT_ALLOWED,
    REASON_POINTER_FORBIDDEN,
    REASON_TEXT_TOO_LONG,
    REASON_UNKNOWN_ACTION,
    REASON_VIEWPORT_OUT_OF_RANGE,
    REASON_VISUAL_FORBIDDEN,
    REASON_ZOOM_OUT_OF_RANGE,
    apply_custom_narrowing,
    capabilities_are_subset,
    evaluate_action,
    evaluate_raw,
)
from app import database
from app.personas.schema import (
    ActionType,
    AllowedKey,
    BaseProfileId,
    CapabilitySet,
    CustomPersonaRequest,
    GeneratePersonaRequest,
    PersonaProfile,
    ProposedAction,
    Provenance,
    ReviewStatus,
)
from app.scanner import DEMO_URL

client = TestClient(app)


@pytest.fixture(autouse=True)
def _isolate_test_runtime(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "scans.sqlite3"))
    monkeypatch.setenv("EVIDENCE_DIR", str(tmp_path / "evidence"))
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.delenv("PERSONA_AI_DISABLED", raising=False)
    yield


def test_builtin_ids_and_schema_round_trip():
    assert set(BUILTIN_PROFILES) == {"keyboard", "screen_reader", "low_vision"}
    for profile in list_builtins():
        raw = profile.model_dump(mode="json")
        restored = PersonaProfile.model_validate(raw)
        assert restored.id == profile.id
        assert restored.provenance == Provenance.BUILT_IN
        assert restored.capabilities.allowed_actions


def test_extra_fields_rejected_on_profile():
    base = get_builtin("keyboard")
    payload = base.model_dump(mode="json")
    payload["secret_grant"] = True
    with pytest.raises(ValidationError):
        PersonaProfile.model_validate(payload)


def test_keyboard_allows_keys_denies_pointer_and_dom():
    kb = get_builtin("keyboard")
    allow = evaluate_action(
        kb, ProposedAction(action=ActionType.KEY_PRESS, key=AllowedKey.TAB)
    )
    assert allow.allowed and allow.reason_code == REASON_ALLOWED

    text = evaluate_action(kb, ProposedAction(action=ActionType.TEXT_ENTRY, text="hi"))
    assert text.allowed

    pointer = evaluate_action(kb, ProposedAction(action=ActionType.POINTER_CLICK))
    assert not pointer.allowed
    assert pointer.reason_code in {
        REASON_ACTION_NOT_PERMITTED,
        REASON_POINTER_FORBIDDEN,
    }

    dom = evaluate_raw(kb, "dom_focus")
    assert not dom.allowed
    assert dom.reason_code in {
        REASON_ACTION_NOT_PERMITTED,
        REASON_DOM_SHORTCUT_FORBIDDEN,
    }

    bad_key = evaluate_raw(kb, "key_press", key="Ctrl+L")
    assert not bad_key.allowed
    assert bad_key.reason_code in {REASON_KEY_NOT_ALLOWED, REASON_UNKNOWN_ACTION}


def test_screen_reader_denies_visual_allows_semantic():
    sr = get_builtin("screen_reader")
    semantic = evaluate_action(sr, ProposedAction(action=ActionType.OBSERVE_SEMANTIC))
    assert semantic.allowed
    aria = evaluate_action(sr, ProposedAction(action=ActionType.OBSERVE_ARIA_SNAPSHOT))
    assert aria.allowed
    visual = evaluate_action(sr, ProposedAction(action=ActionType.OBSERVE_VISUAL_LAYOUT))
    assert not visual.allowed
    assert visual.reason_code in {
        REASON_ACTION_NOT_PERMITTED,
        REASON_VISUAL_FORBIDDEN,
    }
    shot = evaluate_action(sr, ProposedAction(action=ActionType.OBSERVE_SCREENSHOT))
    assert not shot.allowed


def test_low_vision_viewport_bounds():
    lv = get_builtin("low_vision")
    ok = evaluate_action(
        lv,
        ProposedAction(
            action=ActionType.VIEWPORT_CONFIGURE,
            viewport_width=320,
            zoom_percent=200,
        ),
    )
    assert ok.allowed
    wide = evaluate_action(
        lv,
        ProposedAction(action=ActionType.VIEWPORT_CONFIGURE, viewport_width=1920),
    )
    assert not wide.allowed
    assert wide.reason_code == REASON_VIEWPORT_OUT_OF_RANGE
    zoom = evaluate_action(
        lv,
        ProposedAction(action=ActionType.VIEWPORT_CONFIGURE, zoom_percent=400),
    )
    assert not zoom.allowed
    assert zoom.reason_code == REASON_ZOOM_OUT_OF_RANGE


def test_unknown_action_fail_closed():
    kb = get_builtin("keyboard")
    decision = evaluate_raw(kb, "eval_javascript")
    assert not decision.allowed
    assert decision.reason_code == REASON_UNKNOWN_ACTION


def test_text_entry_length_enforced():
    kb = get_builtin("keyboard")
    too_long = "x" * (kb.capabilities.max_text_entry_length + 1)
    decision = evaluate_action(
        kb, ProposedAction(action=ActionType.TEXT_ENTRY, text=too_long)
    )
    assert not decision.allowed
    assert decision.reason_code == REASON_TEXT_TOO_LONG


def test_monotonic_narrowing_and_escalation_rejected():
    request = CustomPersonaRequest(
        base_profile_id=BaseProfileId.KEYBOARD,
        display_name="Keyboard narrow",
        remove_actions=[ActionType.TEXT_ENTRY],
        max_text_entry_length=10,
    )
    narrowed = apply_custom_narrowing(request)
    base = get_builtin("keyboard").capabilities
    assert capabilities_are_subset(narrowed, base)
    assert ActionType.TEXT_ENTRY not in narrowed.allowed_actions

    escalated = CapabilitySet(
        allowed_actions=base.allowed_actions | {ActionType.POINTER_CLICK},
        allowed_keys=base.allowed_keys,
        max_text_entry_length=base.max_text_entry_length,
        pointer_permitted=True,
        programmatic_dom_shortcuts=False,
        visual_only_observation=False,
        semantic_observation=True,
    )
    assert not capabilities_are_subset(escalated, base)

    with pytest.raises(ValueError, match="viewport"):
        apply_custom_narrowing(
            CustomPersonaRequest(
                base_profile_id=BaseProfileId.KEYBOARD,
                display_name="Bad viewport",
                viewport_width_min=320,
                viewport_width_max=640,
            )
        )


def test_custom_persona_api_and_persistence():
    created = client.post(
        "/api/personas/custom",
        json={
            "base_profile_id": "keyboard",
            "display_name": "Keyboard no arrows",
            "remove_keys": ["ArrowUp", "ArrowDown"],
        },
    )
    assert created.status_code == 200
    body = created.json()
    assert body["provenance"] == "user_configured"
    assert body["review_status"] == "active"
    persona_id = body["id"]

    library = client.get("/api/personas/library").json()
    assert any(p["id"] == persona_id for p in library)

    # Built-ins endpoint stays exactly the three stable ids.
    builtins = client.get("/api/personas").json()
    assert {p["id"] for p in builtins} == {"keyboard", "screen_reader", "low_vision"}

    detail = client.get(f"/api/personas/{persona_id}")
    assert detail.status_code == 200
    assert "ArrowUp" not in detail.json()["capabilities"]["allowed_keys"]

    discarded = client.delete(f"/api/personas/{persona_id}")
    assert discarded.status_code == 200
    assert discarded.json()["review_status"] == "discarded"


def test_builtin_immutable_via_api():
    response = client.delete("/api/personas/keyboard")
    assert response.status_code == 422
    accept = client.post("/api/personas/keyboard/accept")
    assert accept.status_code == 422


def test_policy_evaluate_endpoint():
    allowed = client.post(
        "/api/policy/evaluate",
        json={"persona_id": "keyboard", "action": "key_press", "key": "Tab"},
    )
    assert allowed.status_code == 200
    assert allowed.json()["allowed"] is True

    denied = client.post(
        "/api/policy/evaluate",
        json={"persona_id": "keyboard", "action": "pointer_click"},
    )
    assert denied.status_code == 200
    assert denied.json()["allowed"] is False

    missing = client.post(
        "/api/policy/evaluate",
        json={"persona_id": "nope", "action": "key_press", "key": "Tab"},
    )
    assert missing.status_code == 404


def test_draft_cannot_be_selected_or_used_until_accepted():
    base = get_builtin("keyboard")
    draft = PersonaProfile(
        id="ai_testdraft01",
        display_name="Draft keyboard",
        base_profile_id=BaseProfileId.KEYBOARD,
        provenance=Provenance.AI_GENERATED,
        review_status=ReviewStatus.DRAFT,
        needs=base.needs,
        method=base.method,
        limitations=base.limitations,
        capabilities=base.capabilities,
        created_at="2026-01-01T00:00:00+00:00",
        updated_at="2026-01-01T00:00:00+00:00",
    )
    from app.personas.library import save_generated_draft

    save_generated_draft(draft)
    decision = evaluate_action(
        draft, ProposedAction(action=ActionType.KEY_PRESS, key=AllowedKey.TAB)
    )
    assert not decision.allowed
    assert decision.reason_code == REASON_DRAFT_NOT_ACCEPTED

    with pytest.raises(ValueError, match="not active"):
        resolve_selected_personas(["ai_testdraft01"])

    accepted = accept_persona("ai_testdraft01")
    assert accepted.review_status == ReviewStatus.ACTIVE
    resolved = resolve_selected_personas(["ai_testdraft01"])
    assert resolved[0].id == "ai_testdraft01"
    discard_persona("ai_testdraft01")


def test_scan_with_selection_is_metadata_only():
    response = client.post(
        "/api/scans",
        json={
            "url": DEMO_URL,
            "task_target": "Contact us",
            "persona_ids": ["keyboard"],
        },
    )
    assert response.status_code == 200
    result = response.json()
    assert result["app_version"] == "0.4.0"
    assert result["schema_version"] == "2.0"
    assert result["persona_selection"]["governs_execution"] is False
    assert result["persona_selection"]["selected_persona_ids"] == ["keyboard"]
    # Generic scan behavior unchanged vs Checkpoint 3 baseline.
    assert result["summary"]["legacy_issue_count"] == 7
    assert result["summary"]["total_issues"] == 14
    assert result["summary"]["axe_violations"] == 6


def test_default_scan_without_selection():
    response = client.post(
        "/api/scans",
        json={"url": DEMO_URL, "task_target": "Contact us"},
    )
    assert response.status_code == 200
    result = response.json()
    assert result["persona_selection"] is None
    assert {p["id"] for p in result["personas"]} == {
        "keyboard",
        "screen_reader",
        "low_vision",
    }


def test_invalid_persona_selection_rejected():
    response = client.post(
        "/api/scans",
        json={"url": DEMO_URL, "persona_ids": ["not_a_real_persona"]},
    )
    assert response.status_code == 422


def test_ai_generation_not_configured():
    response = client.post(
        "/api/personas/generate",
        json={
            "base_profile_id": "keyboard",
            "requirements": "Prefer Tab and Enter only",
        },
    )
    assert response.status_code == 503
    detail = response.json()["detail"]
    assert detail["status"] == STATUS_NOT_CONFIGURED
    assert detail["persona"] is None


@pytest.mark.asyncio
async def test_ai_generation_mocked_success_and_failures():
    request = GeneratePersonaRequest(
        base_profile_id=BaseProfileId.KEYBOARD,
        requirements="Prefer Tab/Enter; disable unused keys in description only",
        display_name_hint="Mock draft",
    )

    class OkGen:
        async def generate_json(self, prompt: str) -> str:
            assert "base_allowed_actions" in prompt
            assert "screenshot" not in prompt.lower() or "do not" in prompt.lower()
            return json.dumps(
                {
                    "display_name": "Mock keyboard draft",
                    "needs": "Keyboard navigation for form reachability checks",
                    "method": "Tab and Enter via policy-gated runner later",
                    "limitations": "Not a real user; draft requires review",
                    "remove_actions": ["text_entry"],
                    "max_text_entry_length": 0,
                }
            )

    profile, status, reason = await generate_persona_draft(
        request, generator=OkGen(), persist=True
    )
    assert status == STATUS_GENERATED
    assert reason == "ok"
    assert profile is not None
    assert profile.review_status == ReviewStatus.DRAFT
    assert profile.provenance == Provenance.AI_GENERATED
    assert ActionType.TEXT_ENTRY not in profile.capabilities.allowed_actions

    class EscalateGen:
        async def generate_json(self, prompt: str) -> str:
            return json.dumps(
                {
                    "display_name": "Bad",
                    "allowed_actions": ["pointer_click", "dom_click"],
                }
            )

    profile2, status2, _ = await generate_persona_draft(
        request, generator=EscalateGen(), persist=False
    )
    assert profile2 is None
    assert status2 == STATUS_REJECTED

    class EmptyGen:
        async def generate_json(self, prompt: str) -> str:
            return ""

    profile3, status3, _ = await generate_persona_draft(
        request, generator=EmptyGen(), persist=False
    )
    assert profile3 is None
    assert status3 in {STATUS_REJECTED, STATUS_UNAVAILABLE}

    class BoomGen:
        async def generate_json(self, prompt: str) -> str:
            raise TimeoutError("slow")

    profile4, status4, reason4 = await generate_persona_draft(
        request, generator=BoomGen(), persist=False
    )
    assert profile4 is None
    assert status4 == STATUS_UNAVAILABLE
    assert reason4 == "timeout"


def test_coerce_rejects_capability_escalation_fields():
    request = GeneratePersonaRequest(
        base_profile_id=BaseProfileId.SCREEN_READER,
        requirements="semantic only",
    )
    with pytest.raises(Exception):
        _coerce_draft_from_model(
            request,
            {
                "display_name": "Nope",
                "capabilities": {
                    "allowed_actions": ["pointer_click"],
                    "pointer_permitted": True,
                },
            },
        )


def test_selection_metadata_honesty():
    profiles = resolve_selected_personas(["low_vision"])
    meta = selection_metadata(profiles)
    assert meta["governs_execution"] is False
    assert "Checkpoint 5" in meta["note"]
    assert meta["snapshots"][0]["base_profile_id"] == "low_vision"


def test_home_includes_persona_library_controls():
    response = client.get("/")
    assert response.status_code == 200
    assert "persona-library" in response.text
    assert "generate-persona-form" in response.text
    assert "custom-persona-form" in response.text


def test_policy_denies_escalated_custom_profile_in_memory():
    """Even an in-memory tampered profile must fail closed at evaluation time."""
    base = get_builtin("keyboard")
    escalated_caps = CapabilitySet(
        allowed_actions=base.capabilities.allowed_actions | {ActionType.POINTER_CLICK},
        allowed_keys=base.capabilities.allowed_keys,
        max_text_entry_length=base.capabilities.max_text_entry_length,
        pointer_permitted=True,
        programmatic_dom_shortcuts=False,
        visual_only_observation=False,
        semantic_observation=True,
    )
    tampered = PersonaProfile(
        id="custom_tampered01",
        display_name="Tampered keyboard",
        base_profile_id=BaseProfileId.KEYBOARD,
        provenance=Provenance.USER_CONFIGURED,
        review_status=ReviewStatus.ACTIVE,
        needs=base.needs,
        method=base.method,
        limitations=base.limitations,
        capabilities=escalated_caps,
        created_at="2026-01-01T00:00:00+00:00",
        updated_at="2026-01-01T00:00:00+00:00",
    )
    decision = evaluate_action(
        tampered, ProposedAction(action=ActionType.POINTER_CLICK)
    )
    assert not decision.allowed
    assert decision.reason_code == REASON_CAPABILITY_ESCALATION


def test_sqlite_rejects_builtin_overwrite_and_drops_escalated_rows():
    base = get_builtin("keyboard")
    with pytest.raises(ValueError, match="built-in"):
        database.save_persona_profile(
            PersonaProfile(
                id="keyboard",
                display_name="Fake",
                base_profile_id=BaseProfileId.KEYBOARD,
                provenance=Provenance.USER_CONFIGURED,
                review_status=ReviewStatus.ACTIVE,
                needs=base.needs,
                method=base.method,
                limitations=base.limitations,
                capabilities=base.capabilities,
                created_at="2026-01-01T00:00:00+00:00",
                updated_at="2026-01-01T00:00:00+00:00",
            )
        )

    # Insert an escalating document via raw SQL (simulates DB tampering).
    escalated = {
        "schema_version": "1.0",
        "id": "custom_evilpointer",
        "display_name": "Evil",
        "base_profile_id": "keyboard",
        "provenance": "user_configured",
        "review_status": "active",
        "needs": base.needs,
        "method": base.method,
        "limitations": base.limitations,
        "capabilities": {
            "allowed_actions": sorted(
                a.value
                for a in (base.capabilities.allowed_actions | {ActionType.POINTER_CLICK})
            ),
            "allowed_keys": sorted(k.value for k in base.capabilities.allowed_keys),
            "max_text_entry_length": base.capabilities.max_text_entry_length,
            "viewport_width_min": None,
            "viewport_width_max": None,
            "zoom_percent_min": None,
            "zoom_percent_max": None,
            "pointer_permitted": True,
            "programmatic_dom_shortcuts": False,
            "visual_only_observation": False,
            "semantic_observation": True,
        },
        "created_at": "2026-01-01T00:00:00+00:00",
        "updated_at": "2026-01-01T00:00:00+00:00",
    }
    conn = database._connect()
    try:
        conn.execute(
            """INSERT INTO personas(
                id, created_at, updated_at, provenance, status, base_profile_id, document
            ) VALUES(?,?,?,?,?,?,?)""",
            (
                escalated["id"],
                escalated["created_at"],
                escalated["updated_at"],
                escalated["provenance"],
                escalated["review_status"],
                escalated["base_profile_id"],
                json.dumps(escalated),
            ),
        )
        conn.commit()
    finally:
        conn.close()

    assert database.get_persona_profile("custom_evilpointer") is None
    assert all(p.id != "custom_evilpointer" for p in database.list_persona_profiles())
    assert client.get("/api/personas/custom_evilpointer").status_code == 404


def test_custom_api_cannot_bypass_builtin_restrictions():
    # Keyboard base has no viewport support — requesting bounds must 422.
    response = client.post(
        "/api/personas/custom",
        json={
            "base_profile_id": "keyboard",
            "display_name": "Viewport sneak",
            "viewport_width_min": 320,
            "viewport_width_max": 640,
        },
    )
    assert response.status_code == 422

    # Low-vision zoom above base max must 422.
    response2 = client.post(
        "/api/personas/custom",
        json={
            "base_profile_id": "low_vision",
            "display_name": "Zoom sneak",
            "zoom_percent_min": 100,
            "zoom_percent_max": 400,
        },
    )
    assert response2.status_code == 422


def test_ai_unknown_fields_rejected_strict_allowlist():
    request = GeneratePersonaRequest(
        base_profile_id=BaseProfileId.KEYBOARD,
        requirements="narrow keys",
    )
    with pytest.raises(Exception):
        _coerce_draft_from_model(
            request,
            {
                "display_name": "Extra",
                "needs": "x",
                "harmless_looking_extra": "should fail",
            },
        )


def test_sqlite_persistence_survives_reload():
    created = client.post(
        "/api/personas/custom",
        json={
            "base_profile_id": "screen_reader",
            "display_name": "SR narrow keys",
            "remove_keys": ["Home", "End"],
        },
    )
    assert created.status_code == 200
    persona_id = created.json()["id"]
    reloaded = database.get_persona_profile(persona_id)
    assert reloaded is not None
    assert reloaded.display_name == "SR narrow keys"
    assert AllowedKey.HOME not in reloaded.capabilities.allowed_keys
    deny = evaluate_action(
        reloaded, ProposedAction(action=ActionType.KEY_PRESS, key=AllowedKey.HOME)
    )
    assert not deny.allowed


def test_legacy_report_fields_still_present_without_selection():
    response = client.post(
        "/api/scans",
        json={"url": DEMO_URL, "task_target": "Contact us", "use_ai": False},
    )
    assert response.status_code == 200
    result = response.json()
    for key in (
        "schema_version",
        "app_version",
        "issues",
        "summary",
        "keyboard",
        "reflow",
        "personas",
        "engines",
    ):
        assert key in result
    assert result["persona_selection"] is None
    assert result["app_version"] == "0.4.0"
    assert result["schema_version"] == "2.0"


def test_evaluate_rejects_irrelevant_and_unknown_parameters():
    kb = get_builtin("keyboard")
    # key_press must not accept scroll/text/viewport.
    bad = evaluate_action(
        kb,
        ProposedAction(
            action=ActionType.KEY_PRESS,
            key=AllowedKey.TAB,
            text="x",
            scroll_delta_y=10,
        ),
    )
    assert not bad.allowed
    assert bad.reason_code == REASON_INVALID_PARAMETERS

    # scroll must not accept key.
    bad_scroll = evaluate_action(
        kb,
        ProposedAction(action=ActionType.SCROLL, key=AllowedKey.TAB, scroll_delta_y=20),
    )
    assert not bad_scroll.allowed
    assert bad_scroll.reason_code == REASON_INVALID_PARAMETERS

    # observe_* must not accept any params.
    bad_obs = evaluate_action(
        kb,
        ProposedAction(action=ActionType.OBSERVE_SEMANTIC, text="nope"),
    )
    assert not bad_obs.allowed
    assert bad_obs.reason_code == REASON_INVALID_PARAMETERS

    # evaluate_raw rejects unknown kwargs.
    unknown = evaluate_raw(kb, "key_press", key="Tab", selector="#evil")
    assert not unknown.allowed
    assert unknown.reason_code == REASON_INVALID_PARAMETERS
    assert "selector" in unknown.message

    # evaluate_raw rejects coerced-looking wrong types (no bool-as-int).
    bool_width = evaluate_raw(
        get_builtin("low_vision"),
        "viewport_configure",
        viewport_width=True,
    )
    assert not bool_width.allowed
    assert bool_width.reason_code == REASON_INVALID_PARAMETERS

    str_width = evaluate_raw(
        get_builtin("low_vision"),
        "viewport_configure",
        viewport_width="320",
    )
    assert not str_width.allowed
    assert str_width.reason_code == REASON_INVALID_PARAMETERS

    # Valid raw path still allows.
    ok = evaluate_raw(kb, "key_press", key="Tab")
    assert ok.allowed and ok.reason_code == REASON_ALLOWED


def test_proposed_action_strict_rejects_string_coercion():
    with pytest.raises(ValidationError):
        ProposedAction(action=ActionType.VIEWPORT_CONFIGURE, viewport_width="320")
    with pytest.raises(ValidationError):
        ProposedAction(action=ActionType.SCROLL, scroll_delta_y=True)


def test_ai_json_rejects_type_coercion():
    request = GeneratePersonaRequest(
        base_profile_id=BaseProfileId.KEYBOARD,
        requirements="strict types",
    )
    with pytest.raises(GenerationError) as numeric_name:
        _coerce_draft_from_model(request, {"display_name": 123})
    assert "invalid_type_display_name" in str(numeric_name.value.reason)

    with pytest.raises(GenerationError) as text_len_str:
        _coerce_draft_from_model(
            request,
            {"display_name": "Ok", "max_text_entry_length": "10"},
        )
    assert "invalid_type_max_text_entry_length" in str(text_len_str.value.reason)

    with pytest.raises(GenerationError) as text_len_bool:
        _coerce_draft_from_model(
            request,
            {"display_name": "Ok", "max_text_entry_length": True},
        )
    assert "invalid_type_max_text_entry_length" in str(text_len_bool.value.reason)

    with pytest.raises(GenerationError) as pointer_int:
        _coerce_draft_from_model(
            request,
            {"display_name": "Ok", "disable_pointer": 1},
        )
    assert "invalid_type_disable_pointer" in str(pointer_int.value.reason)

    with pytest.raises(GenerationError) as remove_not_list:
        _coerce_draft_from_model(
            request,
            {"display_name": "Ok", "remove_actions": "text_entry"},
        )
    assert "invalid_type_remove_actions" in str(remove_not_list.value.reason)

    with pytest.raises(GenerationError) as remove_item_type:
        _coerce_draft_from_model(
            request,
            {"display_name": "Ok", "remove_keys": [1]},
        )
    assert "invalid_type_remove_keys_item" in str(remove_item_type.value.reason)

    # Valid strict types still succeed.
    profile = _coerce_draft_from_model(
        request,
        {
            "display_name": "Strict draft",
            "needs": "Keyboard-only checks",
            "method": "Tab navigation approximation",
            "limitations": "Not a real user",
            "remove_actions": ["text_entry"],
            "max_text_entry_length": 0,
            "disable_pointer": True,
        },
    )
    assert profile.display_name == "Strict draft"
    assert ActionType.TEXT_ENTRY not in profile.capabilities.allowed_actions


def test_policy_api_rejects_extra_fields():
    response = client.post(
        "/api/policy/evaluate",
        json={
            "persona_id": "keyboard",
            "action": "key_press",
            "key": "Tab",
            "selector": "#x",
        },
    )
    assert response.status_code == 422


def test_policy_api_rejects_numeric_coercion_and_irrelevant_params():
    """StrictInt rejects string/bool numerics; enums still accept JSON strings."""
    # Valid JSON enum strings must still work.
    ok = client.post(
        "/api/policy/evaluate",
        json={"persona_id": "keyboard", "action": "key_press", "key": "Tab"},
    )
    assert ok.status_code == 200
    assert ok.json()["allowed"] is True

    ok_viewport = client.post(
        "/api/policy/evaluate",
        json={
            "persona_id": "low_vision",
            "action": "viewport_configure",
            "viewport_width": 320,
            "zoom_percent": 200,
        },
    )
    assert ok_viewport.status_code == 200
    assert ok_viewport.json()["allowed"] is True

    # Numeric string coercion rejected.
    str_width = client.post(
        "/api/policy/evaluate",
        json={
            "persona_id": "low_vision",
            "action": "viewport_configure",
            "viewport_width": "320",
        },
    )
    assert str_width.status_code == 422

    str_scroll = client.post(
        "/api/policy/evaluate",
        json={
            "persona_id": "keyboard",
            "action": "scroll",
            "scroll_delta_y": "10",
        },
    )
    assert str_scroll.status_code == 422

    # Boolean coercion rejected (bool is not a StrictInt).
    bool_width = client.post(
        "/api/policy/evaluate",
        json={
            "persona_id": "low_vision",
            "action": "viewport_configure",
            "viewport_width": True,
        },
    )
    assert bool_width.status_code == 422

    bool_scroll = client.post(
        "/api/policy/evaluate",
        json={
            "persona_id": "keyboard",
            "action": "scroll",
            "scroll_delta_y": False,
        },
    )
    assert bool_scroll.status_code == 422

    # Irrelevant parameters rejected at the API boundary (422).
    irrelevant_key = client.post(
        "/api/policy/evaluate",
        json={
            "persona_id": "keyboard",
            "action": "key_press",
            "key": "Tab",
            "scroll_delta_y": 5,
        },
    )
    assert irrelevant_key.status_code == 422

    irrelevant_obs = client.post(
        "/api/policy/evaluate",
        json={
            "persona_id": "keyboard",
            "action": "observe_semantic",
            "text": "nope",
        },
    )
    assert irrelevant_obs.status_code == 422

    irrelevant_scroll = client.post(
        "/api/policy/evaluate",
        json={
            "persona_id": "keyboard",
            "action": "scroll",
            "scroll_delta_y": 20,
            "key": "Tab",
        },
    )
    assert irrelevant_scroll.status_code == 422
