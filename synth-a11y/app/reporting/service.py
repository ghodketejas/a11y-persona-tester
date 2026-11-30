"""Orchestrate a read-only results report from stored scans and task runs."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from ..scanner.report import APP_VERSION
from . import compare, dedup, links, metrics, normalize, priority, recommendations, selection
from .contracts import (
    IMPORT_POLICY,
    MAX_FINDINGS,
    REPORT_GENERATION_VERSION,
    REPORT_LIMITATIONS,
    REPORT_SCHEMA_VERSION,
    ReportRequest,
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _finding_dict(item: normalize.NormalizedFinding) -> dict[str, Any]:
    return {
        "finding_id": item.finding_id,
        "kind": item.kind,
        "engine": item.engine,
        "rule_id": item.rule_id,
        "impact": item.impact,
        "title": item.title,
        "page_key": item.page_key,
        "target_key": item.target_key,
        "target_digest": item.target_digest,
        "target_uncertain": item.target_uncertain,
        "wcag_criteria": list(item.wcag_criteria),
        "source_run_id": item.source_run_id,
        "source_kind": item.source_kind,
        "evidence_refs": list(item.evidence_refs),
        "detail": item.detail,
        "persona_id": item.persona_id,
        "task_id": item.task_id,
        "fixture_id": item.fixture_id,
        "planner_mode": item.planner_mode,
        "planner_provenance": item.planner_provenance,
    }


def _group_dict(group: dedup.FindingGroup) -> dict[str, Any]:
    return {
        "group_id": group.group_id,
        "identity_key": group.identity_key,
        "kind": group.kind,
        "engine": group.engine,
        "rule_id": group.rule_id,
        "page_key": group.page_key,
        "target_key": group.target_key,
        "target_digest": group.target_digest,
        "target_uncertain": group.target_uncertain,
        "member_ids": list(group.member_ids),
        "member_count": group.member_count,
        "source_run_ids": list(group.source_run_ids),
        "representative_title": group.representative_title,
        "impacts": list(group.impacts),
        "wcag_criteria": list(group.wcag_criteria),
        "source_counts": {group.engine: group.member_count},
    }


def _provenance(selection_result: selection.SelectionResult) -> dict[str, Any]:
    scans = []
    for scan in selection_result.scans:
        scans.append(
            {
                "scan_id": scan.get("id"),
                "created_at": scan.get("created_at"),
                "app_version": scan.get("app_version"),
                "schema_version": scan.get("schema_version"),
                "url": scan.get("url"),
                "note": (
                    "Generic scan; selected persona metadata does not govern CP3 scanning."
                ),
            }
        )
    runs = []
    for record in selection_result.task_runs:
        runs.append(
            {
                "run_id": record.run_id,
                "created_at": record.created_at,
                "finished_at": record.finished_at,
                "app_version": record.app_version,
                "schema_version": record.schema_version,
                "task_id": record.task.task_id,
                "fixture_id": record.task.scope.fixture_id,
                "persona_id": record.persona.profile.id,
                "persona_digest": record.persona.digest,
                "planner_mode": record.planner_mode,
                "planner_provenance": (
                    record.agent.provenance if record.agent else None
                ),
                "status": record.outcome.status.value,
            }
        )
    return {
        "scans": scans,
        "task_runs": runs,
        "selection_criteria": {
            "requested_scan_ids": selection_result.requested_scan_ids,
            "requested_task_run_ids": selection_result.requested_task_run_ids,
            "deduplicated": True,
        },
        "limits": {"max_findings": MAX_FINDINGS},
        "report_generation_version": REPORT_GENERATION_VERSION,
    }


def build_results_report(request: ReportRequest) -> dict[str, Any]:
    """Pure aggregation over stored records. Never launches a browser or provider."""
    selected = selection.load_selection(request.scan_ids, request.task_run_ids)
    normalized = normalize.normalize_selection(selected.scans, selected.task_runs)
    groups = dedup.group_findings(normalized.findings)
    associations = links.associate_findings(normalized.findings, groups)
    linked_ids = links.linked_scan_group_ids(associations)
    findings_by_id = priority.findings_index(normalized.findings)
    priorities = priority.prioritize_groups(groups, findings_by_id, linked_ids)
    task_metrics = metrics.compute_task_metrics(selected.task_runs)
    persona_cmp = compare.compare_personas(selected.task_runs)
    planner_cmp = compare.compare_planners(selected.task_runs)
    recs = recommendations.build_recommendations(
        groups,
        findings_by_id,
        priorities,
        task_metrics.get("outcome_counts", {}),
    )

    test_conditions = sorted(
        {
            *(
                f"scan_url:{scan.get('url')}"
                for scan in selected.scans
                if scan.get("url")
            ),
            *(
                f"task:{record.task.task_id}|persona:{record.persona.profile.id}|"
                f"planner:{record.planner_mode}|prov:"
                f"{record.agent.provenance if record.agent else 'none'}"
                for record in selected.task_runs
            ),
        }
    )

    report_id = uuid4().hex
    return {
        "report_id": report_id,
        "schema_version": REPORT_SCHEMA_VERSION,
        "generation_version": REPORT_GENERATION_VERSION,
        "app_version": APP_VERSION,
        "created_at": _utc_now(),
        "membership_frozen": True,
        "selection": {
            "requested_scan_ids": selected.requested_scan_ids,
            "requested_task_run_ids": selected.requested_task_run_ids,
            "loaded_scan_ids": selected.loaded_scan_ids,
            "loaded_task_run_ids": selected.loaded_task_run_ids,
            "omissions": [
                {
                    "record_id": item.record_id,
                    "kind": item.kind,
                    "reason": item.reason,
                }
                for item in selected.omissions
            ],
            "findings_truncated": normalized.truncated,
            "non_barrier_outcome_counts": normalized.skipped_non_barrier_outcomes,
        },
        "provenance": _provenance(selected),
        "test_conditions": test_conditions,
        "findings": [_finding_dict(item) for item in normalized.findings],
        "finding_groups": [_group_dict(group) for group in groups],
        "source_finding_count": len(normalized.findings),
        "deduplicated_group_count": len(groups),
        "priorities": [
            {
                "group_id": item.group_id,
                "priority": item.priority,
                "severity": item.severity,
                "explanation": item.explanation,
                "references": list(item.references),
            }
            for item in priorities
        ],
        "associations": [
            {
                "association_id": item.association_id,
                "status": item.status,
                "scan_finding_id": item.scan_finding_id,
                "barrier_finding_id": item.barrier_finding_id,
                "scan_group_id": item.scan_group_id,
                "barrier_group_id": item.barrier_group_id,
                "rationale": item.rationale,
                "source_ids": list(item.source_ids),
            }
            for item in associations
        ],
        "outcomes": [
            {
                "run_id": record.run_id,
                "task_id": record.task.task_id,
                "persona_id": record.persona.profile.id,
                "status": record.outcome.status.value,
                "reason_code": record.outcome.reason_code,
                "planner_mode": record.planner_mode,
                "planner_provenance": (
                    record.agent.provenance if record.agent else None
                ),
            }
            for record in selected.task_runs
        ],
        "metrics": task_metrics,
        "comparisons": {
            "personas": persona_cmp,
            "planners": planner_cmp,
        },
        "recommendations": [
            {
                "recommendation_id": item.recommendation_id,
                "category": item.category,
                "group_id": item.group_id,
                "title": item.title,
                "guidance": item.guidance,
                "verified_facts": list(item.verified_facts),
                "general_guidance": item.general_guidance,
                "evidence_refs": list(item.evidence_refs),
                "related_run_ids": list(item.related_run_ids),
            }
            for item in recs
        ],
        "import_policy": IMPORT_POLICY,
        "limitations": list(REPORT_LIMITATIONS),
        "dedup_rule": (
            "Groups share a structured JSON identity over kind, engine, rule_id, "
            "page_key (path plus the raw query, no fragment; order and encoding "
            "are not normalized), and target_digest (SHA-256 of the "
            "full selector or barrier target — never a truncated selector prefix). "
            "Title, severity and WCAG tags alone never merge findings. Uncertain "
            "targets stay distinct."
        ),
        "priority_rule": (
            "P1 verified barriers; P2 serious+WCAG or scans with a confirmed "
            "evidence-supported barrier association; P3 serious without WCAG or "
            "moderate+WCAG; P4 other confirmed; PU unknown. Possible associations "
            "do not upgrade priority. Severity ≠ priority. AI claims never upgrade priority."
        ),
    }
