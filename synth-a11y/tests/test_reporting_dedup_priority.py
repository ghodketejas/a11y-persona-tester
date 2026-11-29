"""Deduplication, priority and linkage rules."""
from __future__ import annotations

from app.reporting.dedup import group_findings, identity_key
from app.reporting.links import associate_findings, linked_scan_group_ids
from app.reporting.normalize import NormalizedFinding
from app.reporting.priority import prioritize_groups, findings_index


def _finding(**kwargs) -> NormalizedFinding:
    base = dict(
        finding_id="f1",
        kind="scan_issue",
        engine="legacy",
        rule_id="image-alt",
        impact="serious",
        title="Missing alt",
        page_key="demo://inaccessible",
        target_key="img.hero",
        target_uncertain=False,
        wcag_criteria=(),
        source_run_id="s1",
        source_kind="scan",
        evidence_refs=(),
    )
    base.update(kwargs)
    return NormalizedFinding(**base)


def test_dedup_is_order_independent_and_preserves_source_counts():
    a = _finding(finding_id="scan:1:0", source_run_id="s1")
    b = _finding(finding_id="scan:2:0", source_run_id="s2")
    c = _finding(
        finding_id="scan:3:0",
        source_run_id="s3",
        engine="axe",
        rule_id="image-alt",
        title="axe image alt",
    )
    forward = group_findings([a, b, c])
    reverse = group_findings([c, b, a])
    assert [g.group_id for g in forward] == [g.group_id for g in reverse]
    legacy = next(g for g in forward if g.engine == "legacy")
    axe = next(g for g in forward if g.engine == "axe")
    assert legacy.member_count == 2
    assert axe.member_count == 1
    assert identity_key(a) != identity_key(c)


def test_title_or_severity_alone_does_not_merge():
    left = _finding(finding_id="a", title="Same title", impact="serious", target_key="a")
    right = _finding(finding_id="b", title="Same title", impact="serious", target_key="b")
    groups = group_findings([left, right])
    assert len(groups) == 2


def test_priority_tiers_and_stable_tie_break():
    barrier = _finding(
        finding_id="barrier:1",
        kind="task_barrier",
        engine="task_verifier",
        rule_id="control_not_keyboard_operable",
        page_key="fixture:nav/home.html",
        target_key="barrier:control_not_keyboard_operable",
        impact="serious",
        source_run_id="r1",
        source_kind="task_run",
    )
    serious_wcag = _finding(
        finding_id="scan:1:0",
        wcag_criteria=("1.1.1",),
        impact="serious",
        target_key="img.a",
    )
    unknown = _finding(
        finding_id="scan:1:1",
        impact=None,
        target_key="uncertain:scan:1:1",
        target_uncertain=True,
        rule_id="mystery",
    )
    findings = [barrier, serious_wcag, unknown]
    groups = group_findings(findings)
    decisions = prioritize_groups(groups, findings_index(findings), set())
    by_id = {item.group_id: item for item in decisions}
    assert any(item.priority == "P1" for item in decisions)
    assert any(item.priority == "P2" for item in decisions)
    assert any(item.priority == "PU" for item in decisions)
    assert [item.priority for item in decisions] == sorted(
        [item.priority for item in decisions],
        key=lambda p: ["P1", "P2", "P3", "P4", "PU"].index(p),
    )
    assert all(item.explanation for item in decisions)
    assert by_id  # non-empty


def test_no_link_across_distinct_fixture_families():
    scan = _finding(
        finding_id="scan:1:0",
        page_key="demo://inaccessible",
        rule_id="control-name",
        engine="legacy",
    )
    barrier = _finding(
        finding_id="barrier:abcd",
        kind="task_barrier",
        engine="task_verifier",
        rule_id="control_not_keyboard_operable",
        page_key="fixture:nav-contact/home.html",
        target_key="barrier:control_not_keyboard_operable",
        source_run_id="run1",
        source_kind="task_run",
        evidence_refs=("trace:run1:1",),
    )
    groups = group_findings([scan, barrier])
    associations = associate_findings([scan, barrier], groups)
    assert any(item.status == "no_link" for item in associations)
    assert linked_scan_group_ids(associations) == set()


def test_confirmed_link_requires_shared_page_and_evidence():
    scan = _finding(
        finding_id="scan:1:0",
        page_key="fixture:nav/home.html",
        rule_id="control-name",
        evidence_refs=("/api/scans/s/evidence/e1",),
        impact="minor",
    )
    barrier = _finding(
        finding_id="barrier:1",
        kind="task_barrier",
        engine="task_verifier",
        rule_id="control_not_keyboard_operable",
        page_key="fixture:nav/home.html",
        target_key="barrier:control_not_keyboard_operable",
        source_run_id="run1",
        source_kind="task_run",
        evidence_refs=("/api/scans/s/evidence/e1", "trace:run1:2"),
    )
    groups = group_findings([scan, barrier])
    associations = associate_findings([scan, barrier], groups)
    assert any(item.status == "confirmed" for item in associations)
    linked = linked_scan_group_ids(associations)
    decisions = {
        item.group_id: item
        for item in prioritize_groups(groups, findings_index([scan, barrier]), linked)
    }
    scan_group = next(group.group_id for group in groups if group.kind == "scan_issue")
    assert decisions[scan_group].priority == "P2"
    assert "confirmed evidence-supported association" in decisions[scan_group].explanation


def test_possible_association_does_not_upgrade_priority():
    """Possible (no shared evidence) must not be treated as a confirmed barrier link."""
    scan = _finding(
        finding_id="scan:1:0",
        page_key="fixture:nav/home.html",
        rule_id="control-name",
        impact="minor",
        evidence_refs=(),
    )
    barrier = _finding(
        finding_id="barrier:1",
        kind="task_barrier",
        engine="task_verifier",
        rule_id="control_not_keyboard_operable",
        page_key="fixture:nav/home.html",
        target_key="barrier:control_not_keyboard_operable",
        source_run_id="run1",
        source_kind="task_run",
        evidence_refs=("trace:run1:2",),
        impact="serious",
    )
    groups = group_findings([scan, barrier])
    associations = associate_findings([scan, barrier], groups)
    assert any(item.status == "possible" for item in associations)
    assert linked_scan_group_ids(associations) == set()
    decisions = {
        item.group_id: item
        for item in prioritize_groups(
            groups, findings_index([scan, barrier]), linked_scan_group_ids(associations)
        )
    }
    scan_group = next(group.group_id for group in groups if group.kind == "scan_issue")
    assert decisions[scan_group].priority == "P4"
