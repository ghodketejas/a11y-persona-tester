"""Controlled offline HTML fixtures (no network)."""
from __future__ import annotations

from pathlib import Path

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"

DEMO_INACCESSIBLE = "demo://inaccessible"
DEMO_ACCESSIBLE = "demo://accessible"
# Backward-compatible alias used throughout Checkpoint 2 tests.
DEMO_URL = DEMO_INACCESSIBLE

_FIXTURE_FILES = {
    DEMO_INACCESSIBLE: "inaccessible.html",
    DEMO_ACCESSIBLE: "accessible.html",
}


def is_fixture_url(url: str) -> bool:
    return url.strip() in _FIXTURE_FILES


def list_fixture_urls() -> list[str]:
    return list(_FIXTURE_FILES.keys())


def load_fixture_html(url: str) -> str:
    key = url.strip()
    if key not in _FIXTURE_FILES:
        raise KeyError(f"Unknown fixture URL: {url}")
    path = FIXTURES_DIR / _FIXTURE_FILES[key]
    return path.read_text(encoding="utf-8")


def load_expected_outcomes() -> dict:
    path = FIXTURES_DIR / "expected.json"
    import json
    return json.loads(path.read_text(encoding="utf-8"))
