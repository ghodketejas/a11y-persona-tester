"""Test-only provider doubles for Checkpoint 6 (never importable through the API).

They implement the same ``complete(request)`` contract as the Gemini adapter and
see exactly the bytes a live provider would receive (``request.payload_json``).
Results obtained with them demonstrate integration and guard behaviour only;
they say nothing about the planning ability of a real model.
"""
from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass, field

from app.agent.provider import ProviderReply, ProviderRequest, ProviderUsage

DENIED_OUTCOMES = {"denied_by_persona", "denied_by_scope"}


def action(name: str, **params) -> str:
    return json.dumps({"kind": "action", "action": name, **params})


def stop(reason: str, **extra) -> str:
    return json.dumps({"kind": "stop", "stop_reason": reason, **extra})


class RecordingProvider:
    """Base class: keeps every request so tests can inspect exactly what was sent."""

    provider_id = "test-double"
    model_id = "fake-model"

    def __init__(self) -> None:
        self.requests: list[ProviderRequest] = []

    @property
    def payloads(self) -> list[dict]:
        return [json.loads(request.payload_json) for request in self.requests]

    async def complete(self, request: ProviderRequest) -> ProviderReply:
        self.requests.append(request)
        return await self.respond(json.loads(request.payload_json), request)

    async def respond(self, payload: dict, request: ProviderRequest) -> ProviderReply:
        raise NotImplementedError


class ScriptedProvider(RecordingProvider):
    """Returns scripted items in order: reply text, an exception to raise, or ``callable(payload)``."""

    def __init__(self, script, usage: ProviderUsage | None = None, model_id: str = "scripted-fake") -> None:
        super().__init__()
        self._script = list(script)
        self._usage = usage or ProviderUsage()
        self.model_id = model_id

    async def respond(self, payload: dict, request: ProviderRequest) -> ProviderReply:
        if not self._script:
            return ProviderReply(text=stop("cannot_continue"), usage=self._usage)
        item = self._script.pop(0)
        if callable(item):
            item = item(payload)
        if isinstance(item, BaseException):
            raise item
        return ProviderReply(text=item, usage=self._usage)


class HangingProvider(RecordingProvider):
    """Answers the first ``len(script)`` calls, then blocks until cancelled (``entered`` fires)."""

    def __init__(self, script=()) -> None:
        super().__init__()
        self.entered = asyncio.Event()
        self.cancelled = False
        self._script = list(script)

    async def respond(self, payload: dict, request: ProviderRequest) -> ProviderReply:
        if self._script:
            return ProviderReply(text=self._script.pop(0))
        self.entered.set()
        try:
            await asyncio.sleep(3600)
        except asyncio.CancelledError:
            self.cancelled = True
            raise
        raise AssertionError("unreachable")  # pragma: no cover


# --- an observation-dependent planner policy (not a fixed action script) ---------------------------

_TERM = re.compile(r"^\s*-\s*term:\s*(.+?)\s*$")
_DEFINITION = re.compile(r"^\s*-\s*definition:\s*(.+?)\s*$")
_STATUS = re.compile(r"^\s*-\s*status:\s*(.*)$")
_HEADING = re.compile(r'^\s*-\s*heading\s+"(.+?)"')


def _unquote(text: str) -> str:
    return text[1:-1] if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'" else text


def labeled_value(snapshot: str, label: str) -> str | None:
    lines = snapshot.splitlines()
    for index, line in enumerate(lines):
        term = _TERM.match(line)
        if term and _unquote(term.group(1)).strip().casefold() == label.casefold():
            for following in lines[index + 1:index + 3]:
                definition = _DEFINITION.match(following)
                if definition:
                    return _unquote(definition.group(1))
    return None


def status_line(snapshot: str) -> str | None:
    for line in snapshot.splitlines():
        match = _STATUS.match(line)
        if match:
            return match.group(1).strip()
    return None


def headings(snapshot: str) -> list[str]:
    return [match.group(1) for match in map(_HEADING.match, snapshot.splitlines()) if match]


@dataclass
class History:
    """Facts the policy derives from the payload alone; it keeps no state between calls.

    ``entries`` is the bounded window; ``summary`` is the cumulative ``run_summary``
    that survives pruning.
    """

    entries: list[dict] = field(default_factory=list)
    summary: dict = field(default_factory=dict)

    def executed_count(self, name: str) -> int:
        return self.summary.get("executed_counts", {}).get(name, 0)

    def activation_keys(self) -> list[str]:
        return list(self.summary.get("activation_keys_sent", []))

    @property
    def last(self) -> dict | None:
        return self.entries[-1] if self.entries else None

    def last_action(self) -> str | None:
        return self.last["proposed"]["action"] if self.last else None

    def last_key(self) -> str | None:
        return self.last["proposed"].get("key") if self.last else None

    def executed(self, name: str) -> list[dict]:
        return [e for e in self.entries if e["outcome"] == "executed" and e["proposed"]["action"] == name]

    def typed_values(self) -> set[str]:
        return set(self.summary.get("samples_entered", []))

    def activations(self) -> list[dict]:
        return [e for e in self.executed("key_press") if e["proposed"].get("key") in {"Enter", "Space"}]

    def focus_readings(self) -> list[dict]:
        return [e["observation"]["untrusted_page_content"] for e in self.executed("observe_focus_state")
                if e.get("observation")]

    def snapshots(self, after_step: int = 0, before_step: int | None = None) -> list[str]:
        """Full aria texts still in the history window (older ones are omitted by the adapter)."""
        return [e["observation"]["untrusted_page_content"] for e in self.executed("observe_aria_snapshot")
                if e["step"] > after_step and (before_step is None or e["step"] < before_step)
                and e.get("observation") and not e["observation"].get("omitted_from_history")]

    def proposed_ever(self, name: str) -> bool:
        return any(e["proposed"]["action"] == name for e in self.entries)

    def current_focus(self) -> dict | None:
        """The latest focus reading, if no key or text was sent after it (observations do not move focus)."""
        for entry in reversed(self.entries):
            action_name = entry["proposed"]["action"]
            if action_name in {"key_press", "text_entry"} and entry["outcome"] == "executed":
                return None
            if action_name == "observe_focus_state" and entry["outcome"] == "executed" and entry.get("observation"):
                return entry["observation"]["untrusted_page_content"]
        return None


def _focus_signature(focus: dict) -> tuple:
    return ("body",) if focus.get("on_body") else (focus.get("tag"), focus.get("role"), focus.get("name"))


class ObservationDrivenProvider(RecordingProvider):
    """A rule-based stand-in for a model: each decision depends on the observations it was sent.

    It reads only the payload (task brief, permitted actions, history). It does not
    know fixture names, expected headings, confirmation texts or expected values.
    """

    model_id = "observation-driven-fake"

    def __init__(self, capture_screenshot: bool = True, narrow_first: bool = True) -> None:
        super().__init__()
        self.capture_screenshot = capture_screenshot
        self.narrow_first = narrow_first

    async def respond(self, payload: dict, request: ProviderRequest) -> ProviderReply:
        usage = ProviderUsage(input_tokens=len(request.payload_json) // 4, output_tokens=12)
        return ProviderReply(text=self.decide(payload), usage=usage)

    def decide(self, payload: dict) -> str:
        history = History(list(payload.get("history", [])), dict(payload.get("run_summary", {})))
        task, permitted = payload["task"], payload["permitted"]
        if history.last and history.last["outcome"] in DENIED_OUTCOMES:
            return stop("required_step_blocked")
        opening = self._opening(payload, history)
        if opening is not None:
            return opening
        if task["kind"] == "information_retrieval":
            return self._retrieval(task, history, permitted)
        if task["kind"] == "navigation":
            label = task["destination_label"]
            return self._seek_and_activate(history, permitted, lambda f: self._contains_label(f, label),
                                           lambda before, after: any(label.casefold() in h.casefold()
                                                                     for h in headings(after)))
        return self._form(task, history, permitted)

    def _opening(self, payload: dict, history: History) -> str | None:
        """Optionally narrow the viewport, then look at the page before doing anything else."""
        narrow = payload["permitted"].get("viewport_width_min")
        wants_narrow = self.narrow_first and narrow and payload["persona"]["base_profile"] == "low_vision"
        if wants_narrow and history.summary.get("current_viewport_width") is None:
            return action("viewport_configure", viewport_width=narrow)
        if history.executed_count("observe_aria_snapshot") == 0:
            return action("observe_aria_snapshot")
        return None

    def _finish(self, permitted: dict, history: History, claim: str, **extra) -> str:
        wants_shot = self.capture_screenshot and "observe_screenshot" in permitted["actions"]
        if wants_shot and history.executed_count("observe_screenshot") == 0:
            return action("observe_screenshot")
        return stop(claim, **extra)

    def _retrieval(self, task: dict, history: History, permitted: dict) -> str:
        snapshots = history.snapshots()
        if not snapshots:
            return stop("cannot_continue")
        value = labeled_value(snapshots[-1], task["requested_label"])
        if value is None:
            return self._finish(permitted, history, "answer_not_found")
        return self._finish(permitted, history, "answer_found", answer=value)

    def _form(self, task: dict, history: History, permitted: dict) -> str:
        typed = history.typed_values()
        pending = [item for item in task["sample_values"] if item["value"] not in typed]
        focus = history.current_focus()
        if pending and focus is not None and not self._is_button(focus):
            for item in pending:
                if self._equals_label(focus, item["field_label"]):
                    return action("text_entry", text=item["value"])
        if pending:
            return self._tab_or_read_focus(history)
        return self._seek_and_activate(history, permitted, self._is_button, self._status_changed)

    def _seek_and_activate(self, history: History, permitted: dict, is_target, reached) -> str:
        if history.activation_keys():
            return self._after_activation(history, permitted, reached)
        focus = history.current_focus()
        if focus is not None and is_target(focus):
            if history.last_action() != "observe_aria_snapshot":
                return action("observe_aria_snapshot")  # a fresh "before" view to compare against
            return action("key_press", key="Enter")
        return self._tab_or_read_focus(history)

    def _after_activation(self, history: History, permitted: dict, reached) -> str:
        if history.last_action() == "key_press" and history.last_key() in {"Enter", "Space"}:
            return action("observe_aria_snapshot")
        in_window = history.activations()
        if in_window:
            latest = in_window[-1]["step"]
            before = history.snapshots(before_step=latest)
            after = history.snapshots(after_step=latest)
            if after and reached(before[-1] if before else "", after[-1]):
                return self._finish(permitted, history, "task_completed")
        if len(history.activation_keys()) == 1:
            return action("key_press", key="Space")
        return self._finish(permitted, history, "activation_no_effect")

    @staticmethod
    def _status_changed(before: str, after: str) -> bool:
        return status_line(after) is not None and status_line(after) != status_line(before)

    def _tab_or_read_focus(self, history: History) -> str:
        if history.last_action() == "key_press" and history.last_key() == "Tab":
            return action("observe_focus_state")
        if self._completed_a_pass(history):
            return stop("target_not_found")
        return action("key_press", key="Tab")

    @staticmethod
    def _completed_a_pass(history: History) -> bool:
        """Back on the page body, or on a control already seen: one full Tab pass is done."""
        readings = history.focus_readings()
        if not readings:
            return False
        latest = readings[-1]
        earlier = {_focus_signature(f) for f in readings[:-1]}
        return bool(latest.get("on_body")) or _focus_signature(latest) in earlier

    @staticmethod
    def _equals_label(focus: dict, label: str) -> bool:
        return not focus.get("on_body") and focus.get("name", "").strip().casefold() == label.casefold()

    @staticmethod
    def _contains_label(focus: dict, label: str) -> bool:
        return not focus.get("on_body") and label.casefold() in focus.get("name", "").casefold()

    @staticmethod
    def _is_button(focus: dict) -> bool:
        if focus.get("on_body"):
            return False
        return focus.get("role") == "button" or focus.get("tag") == "button" or focus.get("input_type") in {
            "submit", "button"}
