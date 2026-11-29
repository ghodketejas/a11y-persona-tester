"""Validated persistence for deterministic task runs.

Documents are validated when written *and* when read back. A stored row that
no longer validates (tampered, truncated, from a future schema) is treated as
absent rather than trusted.
"""
from __future__ import annotations

from pydantic import ValidationError

from .. import database
from .models import TaskRunRecord

MAX_DOCUMENT_BYTES = 262_144
MAX_LIST_LIMIT = 50


class TaskRunTooLarge(ValueError):
    pass


def save_task_run(record: TaskRunRecord) -> None:
    """Persist a record after re-validating it from its own JSON form."""
    document = record.model_dump_json()
    if len(document.encode("utf-8")) > MAX_DOCUMENT_BYTES:
        raise TaskRunTooLarge("Task run record exceeds the storage size limit")
    TaskRunRecord.model_validate_json(document)
    database.save_task_run_document(
        run_id=record.run_id,
        created_at=record.created_at,
        task_id=record.task.task_id,
        persona_id=record.persona.profile.id,
        status=record.outcome.status.value,
        document=document,
    )


def load_task_run(run_id: str) -> TaskRunRecord | None:
    document = database.get_task_run_document(run_id)
    return _validated_or_none(document) if document is not None else None


def list_task_runs(limit: int = 30) -> list[TaskRunRecord]:
    bounded = max(1, min(int(limit), MAX_LIST_LIMIT))
    records = (_validated_or_none(doc) for doc in database.list_task_run_documents(bounded))
    return [record for record in records if record is not None]


def _validated_or_none(document: str) -> TaskRunRecord | None:
    try:
        return TaskRunRecord.model_validate_json(document)
    except (ValidationError, ValueError):
        return None
