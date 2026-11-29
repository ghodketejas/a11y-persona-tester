"""Bounded, log-safe text helpers for task traces and stored results.

Untrusted text (page content, explanations, exception text) is reduced to a
short single-line string before it is stored or shown. Absolute local paths are
replaced so run records never leak machine layout.
"""
from __future__ import annotations

import re

_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f-\x9f]")
_WINDOWS_PATH = re.compile(r"[A-Za-z]:[\\/][^\s'\"<>|]*")
_UNIX_PATH = re.compile(r"(?<![\w:])/(?:Users|home|tmp|var|etc|opt|root|mnt)/[^\s'\"<>|]*")
_WHITESPACE = re.compile(r"\s+")
ELLIPSIS = "…"


def sanitize_text(value: object, max_length: int) -> str:
    """Return a single-line, path-free, length-bounded string."""
    text = "" if value is None else str(value)
    text = _WINDOWS_PATH.sub("[path]", text)
    text = _UNIX_PATH.sub("[path]", text)
    text = _CONTROL_CHARS.sub(" ", text)
    text = _WHITESPACE.sub(" ", text).strip()
    if len(text) > max_length:
        return text[: max(0, max_length - 1)] + ELLIPSIS
    return text


def has_control_characters(value: str) -> bool:
    return bool(_CONTROL_CHARS.search(value))
