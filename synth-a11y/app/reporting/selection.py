"""Load a bounded report selection from existing storage (read-only)."""
from __future__ import annotations

from dataclasses import dataclass, field

from .. import database
from ..tasks import storage as task_storage
from ..tasks.models import TaskRunRecord
from .contracts import MAX_SCAN_IDS, MAX_TASK_RUN_IDS


@dataclass(frozen=True)
class Omission:
    record_id: str
    kind: str
    reason: str


@dataclass
class SelectionResult:
    requested_scan_ids: list[str]
    requested_task_run_ids: list[str]
    scans: list[dict] = field(default_factory=list)
    task_runs: list[TaskRunRecord] = field(default_factory=list)
    omissions: list[Omission] = field(default_factory=list)

    @property
    def loaded_scan_ids(self) -> list[str]:
        return [str(scan.get("id")) for scan in self.scans if scan.get("id")]

    @property
    def loaded_task_run_ids(self) -> list[str]:
        return [record.run_id for record in self.task_runs]


def _unique_preserve_order(values: list[str]) -> tuple[list[str], list[str]]:
    """Return unique ids in first-seen order and the duplicate ids dropped."""
    seen: set[str] = set()
    unique: list[str] = []
    duplicates: list[str] = []
    for value in values:
        if value in seen:
            duplicates.append(value)
            continue
        seen.add(value)
        unique.append(value)
    return unique, duplicates


def load_selection(
    scan_ids: list[str] | None = None,
    task_run_ids: list[str] | None = None,
) -> SelectionResult:
    """Resolve stored scans and task runs. Missing/corrupt rows become omissions."""
    raw_scans = list(scan_ids or [])
    raw_runs = list(task_run_ids or [])
    if len(raw_scans) > MAX_SCAN_IDS:
        raise ValueError(f"at most {MAX_SCAN_IDS} scan ids are allowed")
    if len(raw_runs) > MAX_TASK_RUN_IDS:
        raise ValueError(f"at most {MAX_TASK_RUN_IDS} task-run ids are allowed")

    unique_scans, dup_scans = _unique_preserve_order(raw_scans)
    unique_runs, dup_runs = _unique_preserve_order(raw_runs)
    result = SelectionResult(
        requested_scan_ids=list(raw_scans),
        requested_task_run_ids=list(raw_runs),
    )
    for dup in dup_scans:
        result.omissions.append(
            Omission(record_id=dup, kind="scan", reason="duplicate_id_ignored")
        )
    for dup in dup_runs:
        result.omissions.append(
            Omission(record_id=dup, kind="task_run", reason="duplicate_id_ignored")
        )

    for scan_id in unique_scans:
        scan = database.get_scan(scan_id)
        if scan is None:
            result.omissions.append(
                Omission(record_id=scan_id, kind="scan", reason="missing_or_unreadable")
            )
            continue
        if not isinstance(scan, dict) or "issues" not in scan:
            result.omissions.append(
                Omission(record_id=scan_id, kind="scan", reason="unsupported_or_corrupt")
            )
            continue
        result.scans.append(scan)

    for run_id in unique_runs:
        record = task_storage.load_task_run(run_id)
        if record is None:
            result.omissions.append(
                Omission(
                    record_id=run_id,
                    kind="task_run",
                    reason="missing_corrupt_or_unsupported",
                )
            )
            continue
        result.task_runs.append(record)

    return result
