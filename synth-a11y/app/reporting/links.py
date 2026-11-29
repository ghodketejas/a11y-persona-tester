"""Associate scan findings with verified task barriers only when evidence supports it."""
from __future__ import annotations

from dataclasses import dataclass

from .dedup import FindingGroup
from .normalize import NormalizedFinding

# Semantic bridge rules: barrier kind -> scan rule ids that may relate when
# page identity also matches. Never sufficient alone.
_BARRIER_RULE_HINTS = {
    "control_not_keyboard_reachable": {
        "keyboard-reach",
        "keyboard-trap",
        "focus-order",
    },
    "control_not_keyboard_operable": {
        "keyboard-operable",
        "button-name",
        "link-name",
        "control-name",
    },
    "fact_without_text_alternative": {
        "image-alt",
        "label",
        "form-label",
        "aria-hidden-focus",
    },
}


@dataclass(frozen=True)
class Association:
    association_id: str
    status: str  # confirmed | possible | no_link | insufficient_evidence
    scan_finding_id: str | None
    barrier_finding_id: str | None
    scan_group_id: str | None
    barrier_group_id: str | None
    rationale: str
    source_ids: tuple[str, ...]


def _page_keys_compatible(left: str, right: str) -> bool:
    if not left or not right or left.startswith("unknown:") or right.startswith("unknown:"):
        return False
    return left == right


def _rules_semantically_related(barrier_rule: str, scan_rule: str) -> bool:
    hints = _BARRIER_RULE_HINTS.get(barrier_rule, set())
    return scan_rule in hints or scan_rule == barrier_rule


def associate_findings(
    findings: list[NormalizedFinding],
    groups: list[FindingGroup],
) -> list[Association]:
    """Return associations. Distinct fixture families without shared page_key → no link."""
    group_by_member = {
        member_id: group
        for group in groups
        for member_id in group.member_ids
    }
    scans = [item for item in findings if item.kind == "scan_issue"]
    barriers = [item for item in findings if item.kind == "task_barrier"]
    associations: list[Association] = []
    index = 0

    if not scans or not barriers:
        associations.append(
            Association(
                association_id="assoc_none",
                status="insufficient_evidence",
                scan_finding_id=None,
                barrier_finding_id=None,
                scan_group_id=None,
                barrier_group_id=None,
                rationale=(
                    "No scan findings, no verified barriers, or both streams empty; "
                    "no issue-to-barrier relationship can be established."
                ),
                source_ids=(),
            )
        )
        return associations

    matched_pairs: set[tuple[str, str]] = set()
    for barrier in barriers:
        barrier_group = group_by_member.get(barrier.finding_id)
        any_compatible_page = False
        for scan in scans:
            scan_group = group_by_member.get(scan.finding_id)
            if not _page_keys_compatible(scan.page_key, barrier.page_key):
                continue
            any_compatible_page = True
            related = _rules_semantically_related(barrier.rule_id, scan.rule_id)
            shared_evidence = bool(set(scan.evidence_refs) & set(barrier.evidence_refs))
            if related and shared_evidence:
                status = "confirmed"
                rationale = (
                    "Compatible page identity, related rule/barrier semantics, and "
                    "shared evidence references. This is supporting association, not "
                    "causal proof."
                )
            elif related:
                status = "possible"
                rationale = (
                    "Compatible page identity and related rule/barrier semantics, "
                    "without shared evidence references. Possible association only."
                )
            else:
                status = "insufficient_evidence"
                rationale = (
                    "Compatible page identity but no documented semantic relationship "
                    "between the scan rule and barrier kind."
                )
            pair = (scan.finding_id, barrier.finding_id)
            if pair in matched_pairs:
                continue
            matched_pairs.add(pair)
            index += 1
            associations.append(
                Association(
                    association_id=f"assoc_{index:04d}",
                    status=status,
                    scan_finding_id=scan.finding_id,
                    barrier_finding_id=barrier.finding_id,
                    scan_group_id=scan_group.group_id if scan_group else None,
                    barrier_group_id=barrier_group.group_id if barrier_group else None,
                    rationale=rationale,
                    source_ids=(scan.source_run_id, barrier.source_run_id),
                )
            )
        if not any_compatible_page:
            index += 1
            associations.append(
                Association(
                    association_id=f"assoc_{index:04d}",
                    status="no_link",
                    scan_finding_id=None,
                    barrier_finding_id=barrier.finding_id,
                    scan_group_id=None,
                    barrier_group_id=barrier_group.group_id if barrier_group else None,
                    rationale=(
                        "Barrier page identity does not match any selected scan page_key "
                        "(for example CP3 demo fixtures versus CP5/6 task fixtures). "
                        "No fabricated benchmark relationship."
                    ),
                    source_ids=(barrier.source_run_id,),
                )
            )

    associations.sort(key=lambda item: item.association_id)
    return associations


def linked_scan_group_ids(associations: list[Association]) -> set[str]:
    """Groups eligible for a priority upgrade: confirmed links only.

    A ``possible`` association is recorded for transparency but must not raise
    priority — that would overstate an unverified relationship.
    """
    return {
        item.scan_group_id
        for item in associations
        if item.status == "confirmed" and item.scan_group_id
    }
