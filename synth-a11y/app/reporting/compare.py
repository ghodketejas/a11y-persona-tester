"""Matched persona and planner comparisons (descriptive, not causal)."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from ..tasks.models import TaskRunRecord


GROUPING_RULE = (
    "Rows pair when task_id, persona capability snapshot digest (for planner "
    "comparisons), and comparable provenance cohort match. Repeated attempts with "
    "the same key are listed as a multiset (all statuses shown); there is no "
    "last-run or best-run selection. Unpaired rows are listed separately. "
    "Comparisons are descriptive, not causal."
)


@dataclass(frozen=True)
class ComparisonRow:
    key: str
    left_label: str
    right_label: str
    left_statuses: tuple[str, ...]
    right_statuses: tuple[str, ...]
    left_run_ids: tuple[str, ...]
    right_run_ids: tuple[str, ...]


def _provenance(record: TaskRunRecord) -> str:
    if record.planner_mode == "deterministic":
        return "deterministic"
    if record.agent is None:
        return "ai_unknown_provenance"
    return record.agent.provenance


def compare_personas(task_runs: list[TaskRunRecord]) -> dict[str, Any]:
    """Compare personas on matched (task_id, planner provenance) conditions."""
    buckets: dict[tuple[str, str], dict[str, list[TaskRunRecord]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for record in task_runs:
        key = (record.task.task_id, _provenance(record))
        buckets[key][record.persona.profile.id].append(record)

    rows: list[dict[str, Any]] = []
    unpaired: list[dict[str, Any]] = []
    for (task_id, provenance), by_persona in sorted(buckets.items()):
        personas = sorted(by_persona)
        if len(personas) < 2:
            for persona_id, records in by_persona.items():
                unpaired.append(
                    {
                        "task_id": task_id,
                        "provenance": provenance,
                        "persona_id": persona_id,
                        "statuses": [r.outcome.status.value for r in records],
                        "run_ids": [r.run_id for r in records],
                        "reason": "fewer than two personas under this matched condition",
                    }
                )
            continue
        baseline = personas[0]
        for other in personas[1:]:
            left = sorted(by_persona[baseline], key=lambda r: r.run_id)
            right = sorted(by_persona[other], key=lambda r: r.run_id)
            rows.append(
                {
                    "task_id": task_id,
                    "provenance": provenance,
                    "left_persona": baseline,
                    "right_persona": other,
                    "left_statuses": [r.outcome.status.value for r in left],
                    "right_statuses": [r.outcome.status.value for r in right],
                    "left_run_ids": [r.run_id for r in left],
                    "right_run_ids": [r.run_id for r in right],
                    "left_digests": sorted({r.persona.digest for r in left}),
                    "right_digests": sorted({r.persona.digest for r in right}),
                }
            )
    return {
        "grouping_rule": GROUPING_RULE,
        "matched_rows": rows,
        "unpaired": unpaired,
        "caveat": (
            "Persona capability differences, fixture variants and repeat counts are "
            "labeled in the rows. Screen-reader-oriented is not a real screen reader; "
            "low vision is not a human simulation."
        ),
    }


def compare_planners(task_runs: list[TaskRunRecord]) -> dict[str, Any]:
    """Compare deterministic vs AI provenance on matched task+persona+digest."""
    buckets: dict[tuple[str, str, str], dict[str, list[TaskRunRecord]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for record in task_runs:
        key = (record.task.task_id, record.persona.profile.id, record.persona.digest)
        buckets[key][_provenance(record)].append(record)

    rows: list[dict[str, Any]] = []
    unpaired: list[dict[str, Any]] = []
    for (task_id, persona_id, digest), by_prov in sorted(buckets.items()):
        left_label = "deterministic"
        # Prefer pairing deterministic with injected_test_double when both exist.
        right_candidates = [
            label for label in sorted(by_prov) if label != left_label
        ]
        if left_label not in by_prov or not right_candidates:
            for label, records in by_prov.items():
                unpaired.append(
                    {
                        "task_id": task_id,
                        "persona_id": persona_id,
                        "persona_digest": digest,
                        "provenance": label,
                        "statuses": [r.outcome.status.value for r in records],
                        "run_ids": [r.run_id for r in records],
                        "reason": "no matched planner counterpart under the same digest",
                    }
                )
            continue
        for right_label in right_candidates:
            left = sorted(by_prov[left_label], key=lambda r: r.run_id)
            right = sorted(by_prov[right_label], key=lambda r: r.run_id)
            rows.append(
                {
                    "task_id": task_id,
                    "persona_id": persona_id,
                    "persona_digest": digest,
                    "left_provenance": left_label,
                    "right_provenance": right_label,
                    "left_statuses": [r.outcome.status.value for r in left],
                    "right_statuses": [r.outcome.status.value for r in right],
                    "left_run_ids": [r.run_id for r in left],
                    "right_run_ids": [r.run_id for r in right],
                    "note": (
                        "Test-double results are not live model performance."
                        if right_label == "injected_test_double"
                        else "Descriptive comparison only."
                    ),
                }
            )
    return {
        "grouping_rule": GROUPING_RULE,
        "matched_rows": rows,
        "unpaired": unpaired,
        "caveat": (
            "Screenshots are not provided to the CP6 model. Planner claims are not "
            "observations. Selected persona metadata on generic scans does not govern "
            "CP3 scanning."
        ),
    }
