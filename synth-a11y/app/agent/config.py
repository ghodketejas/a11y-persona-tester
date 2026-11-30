"""AI planner configuration and readiness (reads the environment; never exposes the key).

Conventions reuse the existing Gemini settings: ``GEMINI_API_KEY`` and
``GEMINI_MODEL``. ``AGENT_GEMINI_MODEL`` optionally overrides the model for the
planner only, and ``AGENT_AI_DISABLED=1`` turns AI planning off even when a key
is present. Readiness is reported as a status; nothing here makes a request.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Mapping

from .gemini import GeminiPlanningProvider, is_valid_model_id

DEFAULT_MODEL = "gemini-3.5-flash-lite"
STATUS_READY = "ready"
STATUS_NOT_CONFIGURED = "not_configured"
STATUS_DISABLED = "disabled"
STATUS_MISCONFIGURED = "misconfigured"
SETUP_INSTRUCTIONS = (
    "Add GEMINI_API_KEY to synth-a11y/.env (never commit it) and restart the app. "
    "Optionally set AGENT_GEMINI_MODEL; AGENT_AI_DISABLED=1 turns the AI planner off."
)
DATA_SHARING_NOTICE = (
    "AI mode sends the task goal, the persona's permitted actions and permitted synthetic observations "
    "from the offline practice page (accessibility-tree text and focus readings) to the configured "
    "Gemini model. No screenshots, real websites, credentials or personal data are sent. The model "
    "cannot declare success: results are verified independently."
)
_TRUTHY = frozenset({"1", "true", "yes", "on"})


@dataclass(frozen=True)
class AgentSettings:
    status: str
    reason_code: str
    model_id: str | None = None
    provider_id: str = "gemini"
    _api_key: str = field(default="", repr=False, compare=False)

    @property
    def ready(self) -> bool:
        return self.status == STATUS_READY

    def public_view(self) -> dict:
        """Readiness for the API/UI. Contains no secret."""
        return {
            "status": self.status,
            "reason_code": self.reason_code,
            "provider": self.provider_id,
            "model": self.model_id,
            "instructions": None if self.ready else SETUP_INSTRUCTIONS,
            "data_sharing_notice": DATA_SHARING_NOTICE,
            "screenshots_sent": False,
        }

    def create_provider(self) -> GeminiPlanningProvider:
        if not self.ready or self.model_id is None:
            raise RuntimeError("AI planner is not ready")
        return GeminiPlanningProvider(self._api_key, self.model_id)


def load_agent_settings(environ: Mapping[str, str] | None = None) -> AgentSettings:
    env = os.environ if environ is None else environ
    if env.get("AGENT_AI_DISABLED", "").strip().lower() in _TRUTHY:
        return AgentSettings(STATUS_DISABLED, "AGENT_AI_DISABLED")
    api_key = env.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return AgentSettings(STATUS_NOT_CONFIGURED, "MISSING_API_KEY")
    model_id = (env.get("AGENT_GEMINI_MODEL", "").strip() or env.get("GEMINI_MODEL", "").strip()
                or DEFAULT_MODEL)
    if not is_valid_model_id(model_id):
        return AgentSettings(STATUS_MISCONFIGURED, "MODEL_ID_INVALID")
    return AgentSettings(STATUS_READY, "READY", model_id=model_id, _api_key=api_key)
