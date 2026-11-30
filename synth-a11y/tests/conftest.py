"""Pytest isolation that runs before application modules are imported.

`app.main` calls load_dotenv(..., override=False). If GEMINI_API_KEY is absent,
a developer .env can inject a real key into the test process. Setting an empty
value here blocks that injection for the whole suite. AGENT_AI_DISABLED and
model overrides, and persona-generation disable flag are cleared the same way so
readiness tests are not polluted by the shell environment.
"""
import os

import pytest

# Empty string (not deleted): dotenv will not override this when override=False.
os.environ["GEMINI_API_KEY"] = ""
os.environ["AGENT_AI_DISABLED"] = ""
os.environ["GEMINI_MODEL"] = ""
os.environ["AGENT_GEMINI_MODEL"] = ""
os.environ["PERSONA_AI_DISABLED"] = ""


@pytest.fixture
def isolated_runtime(tmp_path, monkeypatch):
    """Per-test DB + evidence dir and no Gemini credentials (opt-in for CP5 tests)."""
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "scans.sqlite3"))
    monkeypatch.setenv("EVIDENCE_DIR", str(tmp_path / "evidence"))
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("AGENT_AI_DISABLED", "")
    monkeypatch.setenv("GEMINI_MODEL", "")
    monkeypatch.setenv("AGENT_GEMINI_MODEL", "")
    monkeypatch.setenv("PERSONA_AI_DISABLED", "")
    return tmp_path
