"""Deterministic finding grouping. Identity is documented and order-independent."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from .normalize import NormalizedFinding


def identity_fields(finding: NormalizedFinding) -> dict[str, str]:
    """Structured identity components. Delimiter-safe; not a pipe-joined string."""
    return {
        "kind": finding.kind,
        "engine": finding.engine,
        "rule_id": finding.rule_id,
        "page_key": finding.page_key,
        # Digest of the full target material — never a truncated selector prefix.
        "target_digest": finding.target_digest,
    }


def identity_key(finding: NormalizedFinding) -> str:
    """Canonical JSON identity. Title, severity and WCAG tags are excluded.

    Using JSON object fields avoids collisions that pipe-joined strings can cause
    when page_key or selectors contain ``|`` or other delimiters.
    """
    return json.dumps(
        identity_fields(finding),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def identity_tuple(finding: NormalizedFinding) -> tuple[str, str, str, str, str]:
    """Hashable bucket key equivalent to ``identity_key``."""
    fields = identity_fields(finding)
    return (
        fields["kind"],
        fields["engine"],
        fields["rule_id"],
        fields["page_key"],
        fields["target_digest"],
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
    target_digest: str
    target_uncertain: bool
    member_ids: tuple[str, ...]
    member_count: int
    source_run_ids: tuple[str, ...]
    representative_title: str
    impacts: tuple[str, ...]
    wcag_criteria: tuple[str, ...]


def group_findings(findings: list[NormalizedFinding]) -> list[FindingGroup]:
    buckets: dict[tuple[str, str, str, str, str], list[NormalizedFinding]] = {}
    for finding in findings:
        buckets.setdefault(identity_tuple(finding), []).append(finding)

    groups: list[FindingGroup] = []
    for key_tuple in sorted(buckets):
        members = sorted(buckets[key_tuple], key=lambda item: item.finding_id)
        first = members[0]
        key = identity_key(first)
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
                target_digest=first.target_digest,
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
