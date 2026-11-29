"""Transparent priority tiers. Severity and priority stay distinct."""
from __future__ import annotations

from dataclasses import dataclass

from .dedup import FindingGroup
from .normalize import NormalizedFinding


PRIORITY_ORDER = ("P1", "P2", "P3", "P4", "PU")


@dataclass(frozen=True)
class PriorityDecision:
    group_id: str
    priority: str
    severity: str | None
    explanation: str
    references: tuple[str, ...]


def _has_wcag(group: FindingGroup) -> bool:
    return bool(group.wcag_criteria)


def _best_impact(group: FindingGroup) -> str | None:
    order = {"serious": 0, "moderate": 1, "minor": 2}
    ranked = sorted(
        (impact for impact in group.impacts if impact in order),
        key=lambda value: order[value],
    )
    if ranked:
        return ranked[0]
    return group.impacts[0] if group.impacts else None


def prioritize_groups(
    groups: list[FindingGroup],
    findings_by_id: dict[str, NormalizedFinding],
    linked_group_ids: set[str] | None = None,
) -> list[PriorityDecision]:
    """Assign priority with an explanation. AI claims never upgrade priority."""
    linked = linked_group_ids or set()
    decisions: list[PriorityDecision] = []
    for group in groups:
        severity = _best_impact(group)
        refs = tuple(group.member_ids[:8])
        if group.kind == "task_barrier":
            decisions.append(
                PriorityDecision(
                    group_id=group.group_id,
                    priority="P1",
                    severity=severity,
                    explanation=(
                        "Verified task barrier with probe-confirmed evidence on a "
                        "selected task run. Priority is independent of scan severity labels."
                    ),
                    references=refs,
                )
            )
            continue
        if group.target_uncertain and severity is None:
            decisions.append(
                PriorityDecision(
                    group_id=group.group_id,
                    priority="PU",
                    severity=None,
                    explanation=(
                        "Target identity is uncertain and impact is unknown; "
                        "manual inspection is required."
                    ),
                    references=refs,
                )
            )
            continue
        if group.group_id in linked or (
            severity == "serious" and _has_wcag(group)
        ):
            reason = (
                "Scan finding has a confirmed evidence-supported association with a "
                "verified task barrier on a compatible page."
                if group.group_id in linked
                else "Serious scan impact with mapped WCAG criterion from the source engine."
            )
            decisions.append(
                PriorityDecision(
                    group_id=group.group_id,
                    priority="P2",
                    severity=severity,
                    explanation=reason,
                    references=refs,
                )
            )
            continue
        if severity == "serious" or (severity == "moderate" and _has_wcag(group)):
            decisions.append(
                PriorityDecision(
                    group_id=group.group_id,
                    priority="P3",
                    severity=severity,
                    explanation=(
                        "Serious impact without mapped WCAG, or moderate impact with "
                        "mapped WCAG. Not a conformance score."
                    ),
                    references=refs,
                )
            )
            continue
        if severity is None:
            decisions.append(
                PriorityDecision(
                    group_id=group.group_id,
                    priority="PU",
                    severity=None,
                    explanation="Impact/severity unknown in the source row.",
                    references=refs,
                )
            )
            continue
        decisions.append(
            PriorityDecision(
                group_id=group.group_id,
                priority="P4",
                severity=severity,
                explanation="Confirmed scan finding outside higher priority tiers.",
                references=refs,
            )
        )
    # Stable tie-break: priority order then group_id.
    rank = {name: index for index, name in enumerate(PRIORITY_ORDER)}
    decisions.sort(key=lambda item: (rank.get(item.priority, 99), item.group_id))
    return decisions


def findings_index(findings: list[NormalizedFinding]) -> dict[str, NormalizedFinding]:
    return {item.finding_id: item for item in findings}
