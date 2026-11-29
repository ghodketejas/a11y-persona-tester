"""Deterministic finding grouping. Identity is documented and order-independent."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass

from .normalize import NormalizedFinding


def identity_key(finding: NormalizedFinding) -> str:
    """Comparable target/page + rule/engine + element identity + kind.

    Title, severity and WCAG tags alone never form a group key.
    Uncertain targets stay distinct via their finding-specific target_key.
    """
    return "|".join(
        (
            finding.kind,
            finding.engine,
            finding.rule_id,
            finding.page_key,
            finding.target_key,
        )
    )


def group_id_for_key(key: str) -> str:
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
    return f"grp_{digest[:16]}"


@dataclass(frozen=True)
class FindingGroup:
    group_id: str
    identity_key: str
    kind: str
    engine: str
    rule_id: str
    page_key: str
    target_key: str
    target_uncertain: bool
    member_ids: tuple[str, ...]
    member_count: int
    source_run_ids: tuple[str, ...]
    representative_title: str
    impacts: tuple[str, ...]
    wcag_criteria: tuple[str, ...]


def group_findings(findings: list[NormalizedFinding]) -> list[FindingGroup]:
    buckets: dict[str, list[NormalizedFinding]] = {}
    for finding in findings:
        buckets.setdefault(identity_key(finding), []).append(finding)

    groups: list[FindingGroup] = []
    for key in sorted(buckets):
        members = sorted(buckets[key], key=lambda item: item.finding_id)
        first = members[0]
        impacts = tuple(
            sorted({item.impact for item in members if item.impact is not None})
        )
        criteria = tuple(
            sorted({c for item in members for c in item.wcag_criteria})
        )
        groups.append(
            FindingGroup(
                group_id=group_id_for_key(key),
                identity_key=key,
                kind=first.kind,
                engine=first.engine,
                rule_id=first.rule_id,
                page_key=first.page_key,
                target_key=first.target_key,
                target_uncertain=first.target_uncertain,
                member_ids=tuple(item.finding_id for item in members),
                member_count=len(members),
                source_run_ids=tuple(
                    sorted({item.source_run_id for item in members})
                ),
                representative_title=first.title,
                impacts=impacts,
                wcag_criteria=criteria,
            )
        )
    groups.sort(key=lambda group: (group.kind, group.engine, group.rule_id, group.group_id))
    return groups
