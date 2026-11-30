"""Deduplication, priority and linkage rules."""
from __future__ import annotations

import hashlib
import json

from app.reporting.dedup import group_findings, identity_fields, identity_key
from app.reporting.links import associate_findings, linked_scan_group_ids
from app.reporting.normalize import NormalizedFinding, normalize_page_key, normalize_scan_findings
from app.reporting.priority import prioritize_groups, findings_index


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _finding(**kwargs) -> NormalizedFinding:
    target_key = kwargs.pop("target_key", "img.hero")
    target_digest = kwargs.pop("target_digest", _digest(target_key))
    base = dict(
        finding_id="f1",
        kind="scan_issue",
        engine="legacy",
        rule_id="image-alt",
        impact="serious",
        title="Missing alt",
        page_key="demo://inaccessible",
        target_key=target_key,
        target_digest=target_digest,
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


def test_identity_key_is_structured_json_not_pipe_joined():
    finding = _finding(target_key="a|b|c", page_key="https://ex.test/p?x=1|2")
    key = identity_key(finding)
    parsed = json.loads(key)
    assert parsed == identity_fields(finding)
    assert set(parsed) == {"kind", "engine", "rule_id", "page_key", "target_digest"}
    # Pipe characters in fields must not create ambiguous joined identities.
    other = _finding(
        finding_id="f2",
        target_key="a",
        page_key="https://ex.test/p?x=1",
        engine="legacy|axe",
        rule_id="b|c",
    )
    assert identity_key(finding) != identity_key(other)


def test_distinct_query_and_path_pages_do_not_merge():
    shared = dict(engine="legacy", rule_id="image-alt", target_key="#main img")
    a = _finding(
        finding_id="scan:1:0",
        page_key=normalize_page_key("https://ex.test/items?id=1"),
        **shared,
    )
    b = _finding(
        finding_id="scan:2:0",
        page_key=normalize_page_key("https://ex.test/items?id=2"),
        **shared,
    )
    c = _finding(
        finding_id="scan:3:0",
        page_key=normalize_page_key("https://ex.test/items/"),
        **shared,
    )
    d = _finding(
        finding_id="scan:4:0",
        page_key=normalize_page_key("https://ex.test/items"),
        **shared,
    )
    groups = group_findings([a, b, c, d])
    assert len(groups) == 4
    assert normalize_page_key("https://ex.test/items?id=1") != normalize_page_key(
        "https://ex.test/items?id=2"
    )
    assert normalize_page_key("https://ex.test/items/") != normalize_page_key(
        "https://ex.test/items"
    )


def test_truncated_selector_prefix_does_not_merge_distinct_elements():
    prefix = "div.wrapper > ul > li > button.action-" + ("x" * 180)
    left_selector = prefix + "-left-unique-tail"
    right_selector = prefix + "-right-unique-tail"
    assert left_selector[:200] == right_selector[:200]

    scan = {
        "id": "b" * 32,
        "url": "https://ex.test/form",
        "issues": [
            {
                "id": "control-name",
                "source": "legacy",
                "impact": "serious",
                "title": "Left",
                "selector": left_selector,
            },
            {
                "id": "control-name",
                "source": "legacy",
                "impact": "serious",
                "title": "Right",
                "selector": right_selector,
            },
        ],
        "evidence": [],
    }
    findings = normalize_scan_findings(scan)
    assert findings[0].target_digest != findings[1].target_digest
    assert findings[0].target_key != findings[1].target_key
    groups = group_findings(findings)
    assert len(groups) == 2


def test_genuine_duplicates_still_merge_on_full_selector_and_page():
    selector = "form#request >> button#submit"
    scan_a = {
        "id": "c" * 32,
        "url": "https://ex.test/app?view=edit&tab=main",
        "issues": [
            {
                "id": "button-name",
                "source": "axe",
                "impact": "serious",
                "title": "Name",
                "selector": selector,
            }
        ],
        "evidence": [],
    }
    scan_b = {
        "id": "d" * 32,
        # Same raw query. A different fragment does not make a different page.
        "url": "https://ex.test/app?view=edit&tab=main#section",
        "issues": [
            {
                "id": "button-name",
                "source": "axe",
                "impact": "moderate",
                "title": "Name again",
                "selector": selector,
            }
        ],
        "evidence": [],
    }
    findings = normalize_scan_findings(scan_a) + normalize_scan_findings(scan_b)
    assert findings[0].page_key == findings[1].page_key
    assert findings[0].target_digest == findings[1].target_digest
    groups = group_findings(findings)
    assert len(groups) == 1
    assert groups[0].member_count == 2
    assert groups[0].target_digest == _digest(selector)


def test_repeated_query_order_does_not_merge_findings():
    selector = "a#next"
    shared_issue = {
        "id": "link-name",
        "source": "legacy",
        "impact": "serious",
        "title": "Next",
        "selector": selector,
    }
    first = {
        "id": "e" * 32,
        "url": "https://ex.test/list?tag=a&tag=b",
        "issues": [shared_issue],
        "evidence": [],
    }
    second = {
        "id": "f" * 32,
        "url": "https://ex.test/list?tag=b&tag=a",
        "issues": [shared_issue],
        "evidence": [],
    }
    findings = normalize_scan_findings(first) + normalize_scan_findings(second)
    assert findings[0].page_key != findings[1].page_key
    assert len(group_findings(findings)) == 2
