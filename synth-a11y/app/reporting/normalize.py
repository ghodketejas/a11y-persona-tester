"""Normalize scan issues and verified task barriers into comparable rows."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from ..tasks.models import TaskRunRecord, TerminalStatus
from .contracts import MAX_FINDINGS


@dataclass(frozen=True)
class NormalizedFinding:
    finding_id: str
    kind: str  # scan_issue | task_barrier
    engine: str
    rule_id: str
    impact: str | None
    title: str
    page_key: str
    target_key: str
    target_uncertain: bool
    wcag_criteria: tuple[str, ...]
    source_run_id: str
    source_kind: str  # scan | task_run
    evidence_refs: tuple[str, ...] = ()
    raw_severity: str | None = None
    detail: str = ""
    persona_id: str | None = None
    task_id: str | None = None
    fixture_id: str | None = None
    planner_mode: str | None = None
    planner_provenance: str | None = None


@dataclass
class NormalizeResult:
    findings: list[NormalizedFinding] = field(default_factory=list)
    truncated: bool = False
    skipped_non_barrier_outcomes: dict[str, int] = field(default_factory=dict)


def normalize_page_key(url: str | None) -> str:
    """Stable page identity without fragments. Empty/unknown stays explicit."""
    text = (url or "").strip()
    if not text:
        return "unknown:"
    if text.startswith("fixture:"):
        return text
    parts = urlsplit(text)
    if not parts.scheme and not parts.netloc:
        return f"raw:{text[:200]}"
    path = parts.path or ""
    cleaned = urlunsplit((parts.scheme, parts.netloc, path, "", ""))
    if cleaned.endswith("/") and path not in ("", "/"):
        return cleaned.rstrip("/")
    return cleaned


def _wcag_criteria(issue: dict[str, Any]) -> tuple[str, ...]:
    wcag = issue.get("wcag") if isinstance(issue.get("wcag"), dict) else {}
    criteria = wcag.get("criteria") or []
    if not isinstance(criteria, list):
        return ()
    return tuple(str(item) for item in criteria if isinstance(item, str) and item)


def _target_key(issue: dict[str, Any], finding_id: str) -> tuple[str, bool]:
    selector = issue.get("selector")
    if isinstance(selector, str):
        cleaned = selector.strip()
        if cleaned and cleaned.lower() not in {"unknown", "n/a", "(unknown)"}:
            return cleaned[:200], False
    return f"uncertain:{finding_id}", True


def _scan_engine(issue: dict[str, Any]) -> str:
    source = str(issue.get("source") or issue.get("engine") or "legacy").lower()
    if "axe" in source:
        return "axe"
    if "reflow" in source or issue.get("id") == "horizontal-overflow":
        return "reflow"
    if source in {"legacy", "legacy-dom"}:
        return "legacy"
    return source[:40] or "legacy"


def _scan_rule_id(issue: dict[str, Any]) -> str:
    for key in ("rule_id", "id"):
        value = issue.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()[:80]
    return "unknown_rule"


def normalize_scan_findings(scan: dict[str, Any]) -> list[NormalizedFinding]:
    scan_id = str(scan.get("id") or "")
    page_key = normalize_page_key(str(scan.get("url") or ""))
    findings: list[NormalizedFinding] = []
    issues = scan.get("issues") if isinstance(scan.get("issues"), list) else []
    for index, issue in enumerate(issues):
        if not isinstance(issue, dict):
            continue
        finding_id = f"scan:{scan_id}:{index}"
        target_key, uncertain = _target_key(issue, finding_id)
        impact = issue.get("impact")
        impact_text = impact if isinstance(impact, str) else None
        title = str(issue.get("title") or issue.get("help") or _scan_rule_id(issue))[:300]
        findings.append(
            NormalizedFinding(
                finding_id=finding_id,
                kind="scan_issue",
                engine=_scan_engine(issue),
                rule_id=_scan_rule_id(issue),
                impact=impact_text,
                title=title,
                page_key=page_key,
                target_key=target_key,
                target_uncertain=uncertain,
                wcag_criteria=_wcag_criteria(issue),
                source_run_id=scan_id,
                source_kind="scan",
                evidence_refs=tuple(
                    f"/api/scans/{scan_id}/evidence/{item.get('id')}"
                    for item in (scan.get("evidence") or [])
                    if isinstance(item, dict)
                    and item.get("status") == "captured"
                    and item.get("id")
                )[:6],
                raw_severity=impact_text,
                detail=str(issue.get("help") or issue.get("description") or "")[:300],
            )
        )
    return findings


def normalize_barrier_finding(record: TaskRunRecord) -> NormalizedFinding | None:
    outcome = record.outcome
    if outcome.status != TerminalStatus.ACCESSIBILITY_BARRIER:
        return None
    barrier = outcome.barrier
    if barrier is None or not barrier.probe_confirmed:
        return None
    finding_id = f"barrier:{record.run_id}"
    page_key = f"fixture:{record.task.scope.fixture_id}{record.task.scope.start_path}"
    target_key = f"barrier:{barrier.kind.value}"
    evidence_refs = tuple(
        f"/api/task-runs/{record.run_id}/evidence/{item.evidence_id}"
        for item in record.evidence
    )
    sequence_refs = tuple(
        f"trace:{record.run_id}:{seq}" for seq in barrier.evidence_sequences
    )
    provenance = record.agent.provenance if record.agent else None
    return NormalizedFinding(
        finding_id=finding_id,
        kind="task_barrier",
        engine="task_verifier",
        rule_id=barrier.kind.value,
        impact="serious",
        title=barrier.kind.value.replace("_", " "),
        page_key=page_key,
        target_key=target_key,
        target_uncertain=False,
        wcag_criteria=(),
        source_run_id=record.run_id,
        source_kind="task_run",
        evidence_refs=evidence_refs + sequence_refs,
        raw_severity="serious",
        detail=barrier.detail[:300],
        persona_id=record.persona.profile.id,
        task_id=record.task.task_id,
        fixture_id=record.task.scope.fixture_id,
        planner_mode=record.planner_mode,
        planner_provenance=provenance,
    )


def count_non_barrier_outcomes(records: list[TaskRunRecord]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for record in records:
        status = record.outcome.status.value
        if status == TerminalStatus.ACCESSIBILITY_BARRIER.value:
            continue
        counts[status] = counts.get(status, 0) + 1
    return counts


def normalize_selection(
    scans: list[dict[str, Any]],
    task_runs: list[TaskRunRecord],
) -> NormalizeResult:
    result = NormalizeResult(
        skipped_non_barrier_outcomes=count_non_barrier_outcomes(task_runs)
    )
    for scan in scans:
        for finding in normalize_scan_findings(scan):
            if len(result.findings) >= MAX_FINDINGS:
                result.truncated = True
                return result
            result.findings.append(finding)
    for record in task_runs:
        barrier = normalize_barrier_finding(record)
        if barrier is None:
            continue
        if len(result.findings) >= MAX_FINDINGS:
            result.truncated = True
            return result
        result.findings.append(barrier)
    return result
