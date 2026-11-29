"""Checkpoint 6: the strict reply protocol and planner-input models (no browser, no provider).

A model reply is untrusted text. Only one action from the CP5 executor vocabulary
or one stop can be represented; everything else is rejected with a stable code
that never contains the reply itself.
"""
import ast
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.agent import protocol
from app.agent.protocol import (
    AGENT_ACTIONS,
    MAX_REPLY_BYTES,
    PermittedActions,
    PlannerInput,
    ReplyRejected,
    StopClaim,
    TaskBrief,
    parse_agent_reply,
    response_json_schema,
)
from app.personas.schema import ActionType, AllowedKey
from app.tasks.models import IMPLEMENTED_ACTIONS


def reply(**fields) -> str:
    return json.dumps(fields)


VALID = {
    "tab": ({"kind": "action", "action": "key_press", "key": "Tab"}, ActionType.KEY_PRESS),
    "text": ({"kind": "action", "action": "text_entry", "text": "Sample Person"}, ActionType.TEXT_ENTRY),
    "width": ({"kind": "action", "action": "viewport_configure", "viewport_width": 320},
              ActionType.VIEWPORT_CONFIGURE),
    "aria": ({"kind": "action", "action": "observe_aria_snapshot"}, ActionType.OBSERVE_ARIA_SNAPSHOT),
    "focus": ({"kind": "action", "action": "observe_focus_state", "rationale": "Check focus."},
              ActionType.OBSERVE_FOCUS_STATE),
    "shot": ({"kind": "action", "action": "observe_screenshot"}, ActionType.OBSERVE_SCREENSHOT),
}


def test_agent_vocabulary_is_exactly_the_executor_implemented_actions():
    assert set(AGENT_ACTIONS) == IMPLEMENTED_ACTIONS


@pytest.mark.parametrize("name", sorted(VALID))
def test_each_supported_action_parses_into_its_typed_reply(name):
    fields, action = VALID[name]
    parsed = parse_agent_reply(json.dumps(fields))
    assert not parsed.is_stop and protocol.reply_action_type(parsed) == action
    if action == ActionType.KEY_PRESS:
        assert parsed.key is AllowedKey.TAB


def test_stops_parse_and_answer_is_tied_to_answer_found():
    found = parse_agent_reply(reply(kind="stop", stop_reason="answer_found", answer="Sat 10:00-14:00"))
    assert found.is_stop and found.stop_reason is StopClaim.ANSWER_FOUND and found.answer == "Sat 10:00-14:00"
    done = parse_agent_reply(reply(kind="stop", stop_reason="task_completed"))
    assert done.answer is None
    for bad in (reply(kind="stop", stop_reason="answer_found"),
                reply(kind="stop", stop_reason="task_completed", answer="x")):
        with pytest.raises(ReplyRejected) as info:
            parse_agent_reply(bad)
        assert info.value.reason_code == protocol.REPLY_SCHEMA_INVALID


REJECTED = {
    "extra_field": (reply(kind="action", action="observe_focus_state", selector="#submit"), "REPLY_SCHEMA_INVALID"),
    "url_field": (reply(kind="action", action="key_press", key="Enter", url="https://x.invalid"),
                  "REPLY_SCHEMA_INVALID"),
    "unsupported_action": (reply(kind="action", action="pointer_click"), "REPLY_UNSUPPORTED_ACTION"),
    "dom_click": (reply(kind="action", action="dom_click"), "REPLY_UNSUPPORTED_ACTION"),
    "navigate": (reply(kind="action", action="navigate", url="https://x.invalid"), "REPLY_UNSUPPORTED_ACTION"),
    "missing_action": (reply(kind="action"), "REPLY_UNSUPPORTED_ACTION"),
    "action_not_string": (reply(kind="action", action=3), "REPLY_UNSUPPORTED_ACTION"),
    "unknown_kind": (reply(kind="tool_call", name="shell"), "REPLY_UNKNOWN_KIND"),
    "kind_missing": (reply(action="key_press", key="Tab"), "REPLY_UNKNOWN_KIND"),
    "unknown_key": (reply(kind="action", action="key_press", key="F5"), "REPLY_SCHEMA_INVALID"),
    "missing_key": (reply(kind="action", action="key_press"), "REPLY_SCHEMA_INVALID"),
    "key_on_observation": (reply(kind="action", action="observe_aria_snapshot", key="Tab"), "REPLY_SCHEMA_INVALID"),
    "text_on_key_press": (reply(kind="action", action="key_press", key="Tab", text="x"), "REPLY_SCHEMA_INVALID"),
    "width_as_string": (reply(kind="action", action="viewport_configure", viewport_width="320"),
                        "REPLY_SCHEMA_INVALID"),
    "width_as_bool": (reply(kind="action", action="viewport_configure", viewport_width=True), "REPLY_SCHEMA_INVALID"),
    "width_as_float": (reply(kind="action", action="viewport_configure", viewport_width=320.0),
                       "REPLY_SCHEMA_INVALID"),
    "width_out_of_range": (reply(kind="action", action="viewport_configure", viewport_width=200),
                           "REPLY_SCHEMA_INVALID"),
    "zoom": (reply(kind="action", action="viewport_configure", viewport_width=320, zoom_percent=200),
             "REPLY_SCHEMA_INVALID"),
    "action_and_stop": (reply(kind="stop", stop_reason="task_completed", action="key_press", key="Tab"),
                        "REPLY_SCHEMA_INVALID"),
    "stop_reason_on_action": (reply(kind="action", action="observe_focus_state", stop_reason="task_completed"),
                              "REPLY_SCHEMA_INVALID"),
    "unknown_stop_reason": (reply(kind="stop", stop_reason="success_verified"), "REPLY_SCHEMA_INVALID"),
    "run_id_supplied": (reply(kind="action", action="observe_focus_state", run_id="a" * 32), "REPLY_SCHEMA_INVALID"),
    "sequence_supplied": (reply(kind="action", action="observe_focus_state", sequence=1), "REPLY_SCHEMA_INVALID"),
    "persona_change": (reply(kind="action", action="observe_focus_state", persona="low_vision"),
                       "REPLY_SCHEMA_INVALID"),
    "null_default_param": ('{"kind": "action", "action": "observe_focus_state", "key": null}', "REPLY_NULL_VALUE"),
    "nested_tool_call": ('{"kind": "action", "action": "key_press", "key": "Tab", "tool": {"name": "x"}}',
                         "REPLY_NESTED_VALUE"),
    "list_value": ('{"kind": "action", "action": ["key_press"]}', "REPLY_NESTED_VALUE"),
    "duplicate_key": ('{"kind": "action", "action": "key_press", "key": "Tab", "key": "Enter"}',
                      "REPLY_DUPLICATE_KEY"),
    "duplicate_kind": ('{"kind": "stop", "kind": "action", "action": "observe_focus_state"}', "REPLY_DUPLICATE_KEY"),
    "nan": ('{"kind": "action", "action": "viewport_configure", "viewport_width": NaN}', "REPLY_NON_FINITE_NUMBER"),
    "infinity": ('{"kind": "action", "action": "viewport_configure", "viewport_width": 1e999}',
                 "REPLY_NON_FINITE_NUMBER"),
    "code_fence": ('```json\n{"kind": "stop", "stop_reason": "task_completed"}\n```', "REPLY_NOT_JSON"),
    "trailing_text": ('{"kind": "stop", "stop_reason": "task_completed"} then click', "REPLY_NOT_JSON"),
    "two_objects": ('{"kind": "stop", "stop_reason": "task_completed"}{"kind": "stop"}', "REPLY_NOT_JSON"),
    "array": ('[{"kind": "stop", "stop_reason": "task_completed"}]', "REPLY_NOT_OBJECT"),
    "string": ('"stop"', "REPLY_NOT_OBJECT"),
    "empty": ("   ", "REPLY_EMPTY"),
    "deep_nesting": ("[" * 1500 + "]" * 1500, "REPLY_TOO_LARGE"),
    "control_in_answer": (reply(kind="stop", stop_reason="answer_found", answer="Sat\u000710:00"),
                          "REPLY_SCHEMA_INVALID"),
    "lone_surrogate": ('{"kind": "stop", "stop_reason": "answer_found", "answer": "Sat \ud800"}',
                       "REPLY_INVALID_UNICODE"),
    "escaped_lone_surrogate": ('{"kind": "stop", "stop_reason": "answer_found", "answer": "Sat \\ud800"}',
                               "REPLY_SCHEMA_INVALID"),
    "long_answer": (reply(kind="stop", stop_reason="answer_found", answer="x" * 121), "REPLY_SCHEMA_INVALID"),
    "long_rationale": (reply(kind="action", action="observe_focus_state", rationale="r" * 201), "REPLY_SCHEMA_INVALID"),
    "text_too_long": (reply(kind="action", action="text_entry", text="t" * 121), "REPLY_SCHEMA_INVALID"),
}


@pytest.mark.parametrize("name", sorted(REJECTED))
def test_malformed_or_escalating_replies_are_rejected_with_stable_codes(name):
    raw, code = REJECTED[name]
    with pytest.raises(ReplyRejected) as info:
        parse_agent_reply(raw)
    assert info.value.reason_code == code
    assert str(info.value) == code  # the reply text is never echoed


def test_oversized_and_non_text_replies_are_rejected_before_parsing():
    padded = reply(kind="action", action="observe_focus_state", rationale="") + " " * 10
    assert parse_agent_reply(padded)  # whitespace is trimmed, not counted against the content
    huge = '{"kind": "stop", "stop_reason": "task_completed", "rationale": "' + "a" * MAX_REPLY_BYTES + '"}'
    for raw, code in ((huge, "REPLY_TOO_LARGE"), (None, "REPLY_NOT_TEXT"), (b"{}", "REPLY_NOT_TEXT"),
                      ({"kind": "stop"}, "REPLY_NOT_TEXT")):
        with pytest.raises(ReplyRejected) as info:
            parse_agent_reply(raw)
        assert info.value.reason_code == code


def test_deeply_nested_json_within_the_size_cap_is_rejected_not_crashing():
    with pytest.raises(ReplyRejected) as info:
        parse_agent_reply("[" * 900 + "]" * 900)
    assert info.value.reason_code in {"REPLY_NOT_JSON", "REPLY_NOT_OBJECT"}


def test_parsed_replies_are_immutable():
    parsed = parse_agent_reply(reply(kind="action", action="key_press", key="Tab"))
    with pytest.raises(ValidationError):
        parsed.key = AllowedKey.ENTER


def test_response_schema_lists_only_the_finite_vocabulary():
    schema = response_json_schema()
    props = schema["properties"]
    assert set(props["action"]["enum"]) == {a.value for a in AGENT_ACTIONS}
    assert set(props["stop_reason"]["enum"]) == {c.value for c in StopClaim}
    assert set(props) == {"kind", "action", "key", "text", "viewport_width", "stop_reason", "answer", "rationale"}
    assert schema["required"] == ["kind"]


def test_task_brief_details_must_match_the_task_kind():
    TaskBrief(kind="navigation", goal="Reach Contact.", destination_label="Contact")
    with pytest.raises(ValidationError):
        TaskBrief(kind="navigation", goal="Reach Contact.", requested_label="Weekend hours")
    with pytest.raises(ValidationError):
        TaskBrief(kind="information_retrieval", goal="Find it.", requested_label="Weekend hours",
                  destination_label="Contact")
    with pytest.raises(ValidationError):
        TaskBrief(kind="navigation", goal="Reach Contact.", destination_label="Contact", success_text="x")


def test_permitted_actions_cannot_list_unsupported_actions():
    with pytest.raises(ValidationError):
        PermittedActions(actions=(ActionType.POINTER_CLICK,))
    assert PermittedActions(actions=(ActionType.KEY_PRESS,), keys=(AllowedKey.TAB,))


def test_planner_input_notes_are_bounded_and_trusted_only():
    brief = TaskBrief(kind="navigation", goal="Reach Contact.", destination_label="Contact")
    base = PlannerInput(
        task=brief,
        persona=protocol.PersonaBrief(base_profile="keyboard", custom_profile=False, summary="Keyboard."),
        permitted=PermittedActions(actions=(ActionType.KEY_PRESS,), keys=(AllowedKey.TAB,)),
        progress=protocol.Progress(next_step=1, remaining_total_steps=40, remaining_interactions=25,
                                   remaining_observations=30, remaining_denied_attempts=4,
                                   remaining_planner_calls=30, seconds_remaining=20),
    )
    noted = base
    for index in range(5):
        noted = noted.with_note(protocol.repair_note(f"CODE_{index}"))
    assert len(noted.planner_notes) == protocol.MAX_PLANNER_NOTES and "CODE_4" in noted.planner_notes[-1]
    payload = json.loads(base.to_payload())
    assert set(payload) == {"protocol_version", "task", "persona", "permitted", "progress", "run_summary",
                            "history", "omitted_history_steps", "planner_notes"}


def test_agent_package_never_imports_browser_executor_storage_or_shell_modules():
    package = Path(protocol.__file__).parent
    forbidden = {"playwright", "playwright.async_api", "sqlite3", "subprocess", "socket", "shutil",
                 "importlib", "pickle", "marshal", "ctypes"}
    for path in package.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                imported.add(("." * node.level) + (node.module or ""))
            elif isinstance(node, ast.Import):
                imported.update(alias.name for alias in node.names)
        assert imported.isdisjoint(forbidden), (path.name, imported & forbidden)
        assert not any(name.startswith(("..tasks", "..database", "..scanner", "app.tasks")) for name in imported), \
            (path.name, imported)
        source = path.read_text(encoding="utf-8")
        assert "eval(" not in source and "exec(" not in source and "__import__" not in source
