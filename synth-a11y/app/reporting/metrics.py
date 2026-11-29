"""Explicit task completion metrics with denominators and provenance cohorts."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any

from ..tasks.catalog import list_tasks
from ..tasks.models import TaskRunRecord, TerminalStatus

EVALUABLE_STATUSES = frozenset(
    {
        TerminalStatus.SUCCESS.value,
        TerminalStatus.ACCESSIBILITY_BARRIER.value,
        TerminalStatus.NOT_OBSERVED.value,
    }
)


@dataclass(frozen=True)
class RateMetric:
    name: str
    numerator: int
    denominator: int
    available: bool
    value: float | None
    definition: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "numerator": self.numerator,
            "denominator": self.denominator,
            "available": self.available,
            "value": self.value,
            "definition": self.definition,
        }


def rate(name: str, numerator: int, denominator: int, definition: str) -> RateMetric:
    if denominator <= 0:
        return RateMetric(name, numerator, 0, False, None, definition)
    return RateMetric(
        name,
        numerator,
        denominator,
        True,
        numerator / denominator,
        definition,
    )


def _provenance_label(record: TaskRunRecord) -> str:
    if record.planner_mode == "deterministic":
        return "deterministic"
    if record.agent is None:
        return "ai_unknown_provenance"
    return record.agent.provenance


def compute_task_metrics(task_runs: list[TaskRunRecord]) -> dict[str, Any]:
    status_counts = Counter(record.outcome.status.value for record in task_runs)
    all_statuses = {status.value: 0 for status in TerminalStatus}
    all_statuses.update(status_counts)

    attempted = len(task_runs)
    successes = status_counts.get(TerminalStatus.SUCCESS.value, 0)
    completion = rate(
        "task_completion_rate",
        successes,
        attempted,
        "independently verified success / all selected attempted runs",
    )
    evaluable = sum(status_counts.get(status, 0) for status in EVALUABLE_STATUSES)
    evaluable_success = rate(
        "success_among_evaluable_outcomes",
        successes,
        evaluable,
        (
            "success / (success + accessibility_barrier + not_observed); "
            "errors and restrictions are excluded from this optional subset only"
        ),
    )

    pairs = {(record.task.task_id, record.persona.profile.id) for record in task_runs}
    catalog_tasks = {task.task_id for task in list_tasks()}
    personas_seen = {record.persona.profile.id for record in task_runs}
    expected_pairs = {
        (task_id, persona_id)
        for task_id in catalog_tasks
        for persona_id in personas_seen
    } if personas_seen else set()
    missing_pairs = sorted(expected_pairs - pairs)

    totals = {
        "total_steps": 0,
        "interactions": 0,
        "observations": 0,
        "denied_attempts": 0,
        "network_denials": 0,
        "elapsed_ms": 0,
    }
    for record in task_runs:
        totals["total_steps"] += record.counts.total_steps
        totals["interactions"] += record.counts.interactions
        totals["observations"] += record.counts.observations
        totals["denied_attempts"] += record.counts.denied_attempts
        totals["network_denials"] += record.counts.network_denials
        totals["elapsed_ms"] += record.counts.elapsed_ms

    cohorts: dict[str, dict[str, Any]] = {}
    by_cohort: dict[str, list[TaskRunRecord]] = defaultdict(list)
    for record in task_runs:
        by_cohort[_provenance_label(record)].append(record)
    for label, rows in sorted(by_cohort.items()):
        cohort_success = sum(
            1 for row in rows if row.outcome.status == TerminalStatus.SUCCESS
        )
        cohort_rate = rate(
            "task_completion_rate",
            cohort_success,
            len(rows),
            "success / attempted runs in this provenance cohort",
        )
        note = None
        if label == "injected_test_double":
            note = (
                "Injected test double — integration evidence only, not live AI performance."
            )
        elif label == "live_provider":
            note = "Live provider provenance as stored on the record; accuracy not certified here."
        elif label == "deterministic":
            note = "Scripted planner; no model provider involved."
        cohorts[label] = {
            "attempted": len(rows),
            "outcome_counts": dict(Counter(r.outcome.status.value for r in rows)),
            "completion": cohort_rate.to_dict(),
            "note": note,
        }

    return {
        "configured_catalog_tasks": len(catalog_tasks),
        "executed_attempts": attempted,
        "unique_task_persona_pairs": len(pairs),
        "missing_pairs_for_seen_personas": [
            {"task_id": task_id, "persona_id": persona_id}
            for task_id, persona_id in missing_pairs
        ],
        "outcome_counts": all_statuses,
        "completion": completion.to_dict(),
        "success_among_evaluable": evaluable_success.to_dict(),
        "aggregates": {
            **totals,
            "sample_size": attempted,
            "units": {
                "elapsed_ms": "milliseconds",
                "total_steps": "trace events",
                "interactions": "interaction actions",
                "observations": "observation actions",
                "denied_attempts": "denied proposals",
                "network_denials": "blocked network requests",
            },
            "definition": (
                "Sums across selected attempted runs. Not weighted by trace length "
                "for completion rate."
            ),
        },
        "cohorts_by_planner_provenance": cohorts,
        "non_violation_outcomes_note": (
            "policy_denied, scope_denied, timeout, step_limit, planner_error, cancelled, "
            "execution_error and not_observed are recorded as outcomes, not accessibility "
            "violations."
        ),
    }
