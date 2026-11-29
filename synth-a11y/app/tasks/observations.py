"""Pure parsing of permitted observation text (no browser, no task data).

Shared by the deterministic retrieval planner and by trusted verification, so a
claimed fact is checked the same way it was read: as the ``definition`` that
follows ``term: <label>`` in an aria snapshot, not as a substring found anywhere.
"""
from __future__ import annotations

import re

_TERM_LINE = re.compile(r"^\s*-\s*term:\s*(.+?)\s*$")
_DEFINITION_LINE = re.compile(r"^\s*-\s*definition:\s*(.+?)\s*$")
_DEFINITION_LOOKAHEAD = 3


def extract_labeled_value(snapshot_text: str, label: str) -> str | None:
    """Value of the ``definition`` that follows ``term: <label>`` in an aria snapshot."""
    lines = snapshot_text.splitlines()
    for index, line in enumerate(lines):
        term = _TERM_LINE.match(line)
        if term and _same_label(_strip_quotes(term.group(1)), label):
            return _next_definition(lines[index + 1:])
    return None


def _same_label(observed: str, wanted: str) -> bool:
    return observed.strip().casefold() == wanted.casefold()


def _next_definition(lines: list[str]) -> str | None:
    for line in lines[:_DEFINITION_LOOKAHEAD]:
        definition = _DEFINITION_LINE.match(line)
        if definition:
            return _strip_quotes(definition.group(1))
    return None


def _strip_quotes(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
        return value[1:-1]
    return value
