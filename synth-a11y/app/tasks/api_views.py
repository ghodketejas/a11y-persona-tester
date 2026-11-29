"""Response shaping for the task API (read-only views over validated records)."""
from __future__ import annotations

from pathlib import Path

from ..agent.config import load_agent_settings
from ..personas.schema import ActionType
from ..scanner.evidence import safe_evidence_path
from .catalog import list_tasks
from .models import IMPLEMENTED_ACTIONS, TASK_RUN_SCHEMA_VERSION, TaskRunRecord

CATALOG_LIMITATIONS = (
    "Tasks run only on reviewed, offline, in-memory fixtures. External URLs are refused.",
    "Fixture design expectations describe these controlled pages only; they do not "
    "generalize to real websites or to people with disabilities.",
    "Keyboard, screen-reader-oriented and low-vision profiles are testing approximations, "
    "not disability simulation, an actual screen reader, or WCAG certification.",
    "AI mode is opt-in per run. The model only proposes one step at a time; persona policy, "
    "the Scope Guard and trusted verification decide what runs and what the result is.",
)


def planner_modes_payload() -> dict:
    """Planner choices for the UI. Readiness only; never a secret."""
    return {
        "default": "deterministic",
        "deterministic": {"status": "ready", "sends_data_to_provider": False},
        "ai": {**load_agent_settings().public_view(), "sends_data_to_provider": True},
    }


def task_catalog_payload() -> dict:
    unsupported = sorted(a.value for a in ActionType if a not in IMPLEMENTED_ACTIONS)
    return {
        "mode": "offline_fixture",
        "external_runs": "refused",
        "schema_version": TASK_RUN_SCHEMA_VERSION,
        "tasks": [task.to_public_summary() for task in list_tasks()],
        "implemented_actions": sorted(a.value for a in IMPLEMENTED_ACTIONS),
        "unsupported_actions": unsupported,
        "planner_modes": planner_modes_payload(),
        "limitations": list(CATALOG_LIMITATIONS),
    }


def task_run_detail_payload(record: TaskRunRecord) -> dict:
    """Full validated record plus evidence links. Data is untrusted for display."""
    document = record.model_dump(mode="json")
    document["evidence_links"] = [
        {
            "evidence_id": item.evidence_id,
            "url": f"/api/task-runs/{record.run_id}/evidence/{item.evidence_id}",
        }
        for item in record.evidence
    ]
    return document


def evidence_file_for_run(record: TaskRunRecord, evidence_id: str) -> Path:
    """Resolve a stored screenshot only when persona AND scope permitted it."""
    known = {item.evidence_id for item in record.evidence}
    if evidence_id not in known:
        raise LookupError("unknown evidence id")
    if not _screenshots_permitted(record):
        raise LookupError("screenshots were not permitted for this run")
    path = safe_evidence_path(record.run_id, evidence_id)
    if not path.is_file():
        raise LookupError("evidence file missing")
    return path


def _screenshots_permitted(record: TaskRunRecord) -> bool:
    capabilities = record.persona.profile.capabilities
    wanted = ActionType.OBSERVE_SCREENSHOT
    return (
        wanted in capabilities.allowed_actions
        and capabilities.visual_only_observation
        and wanted in record.task.scope.permitted_actions
    )
