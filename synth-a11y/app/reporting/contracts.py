"""Typed contracts for Checkpoint 7 results reports (schema 1.0).

Separate from scan schema 2.0 and task-run schema 1.1. A report is a
reproducible selection of explicit stored scan and task-run identifiers.
"""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

REPORT_SCHEMA_VERSION: Literal["1.0"] = "1.0"
REPORT_GENERATION_VERSION: Literal["1.0"] = "1.0"

MAX_SCAN_IDS = 20
MAX_TASK_RUN_IDS = 50
MAX_FINDINGS = 500
MAX_EXPORT_BYTES = 1_048_576
MAX_REQUEST_BODY_BYTES = 65_536
MAX_SAVED_REPORT_BYTES = 1_048_576

SafeRecordId = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{1,64}$")]

STRICT = ConfigDict(extra="forbid", strict=True)
STRICT_FROZEN = ConfigDict(extra="forbid", strict=True, frozen=True)

IMPORT_POLICY = (
    "Findings import is deferred. Course and roadmap vision mention a Findings "
    "Prioritizer that may later accept imports, but no required import format is "
    "specified for Checkpoint 7. Verified local scan and task-run observations are "
    "the only ranked sources. Imported claims are not accepted as verified results."
)

REPORT_LIMITATIONS = (
    "Reports aggregate reviewed offline fixtures and stored local records only.",
    "Deduplication is heuristic and identity-based; overlapping engines stay separate.",
    "Issue-to-barrier links require compatible page identity and evidence; co-occurrence "
    "is not causal proof.",
    "Task completion rates use explicit denominators; empty denominators are unavailable.",
    "Injected planner test doubles are never live model performance.",
    "Screen-reader-oriented and low-vision personas are testing approximations, not "
    "real assistive technology or human simulation.",
    "No WCAG certification, legal compliance score, or representative disabled-user claim.",
    IMPORT_POLICY,
)


class ReportRequest(BaseModel):
    """Bounded selection of stored records. No paths, URLs, SQL or model instructions."""

    model_config = STRICT

    scan_ids: Annotated[list[SafeRecordId], Field(default_factory=list, max_length=MAX_SCAN_IDS)]
    task_run_ids: Annotated[
        list[SafeRecordId], Field(default_factory=list, max_length=MAX_TASK_RUN_IDS)
    ]
    persist: Annotated[bool, Field(default=False)] = False

    @field_validator("scan_ids", "task_run_ids")
    @classmethod
    def _reject_blank_ids(cls, values: list[str]) -> list[str]:
        for item in values:
            if not item or not item.strip():
                raise ValueError("record ids must be non-empty")
        return values


class ExportRequest(ReportRequest):
    """Same selection plus a fixed export format."""

    format: Literal["json", "html", "csv"] = "json"
