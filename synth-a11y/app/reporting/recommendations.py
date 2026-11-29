"""Deterministic, evidence-grounded remediation recommendations."""
from __future__ import annotations

from dataclasses import dataclass

from .dedup import FindingGroup
from .normalize import NormalizedFinding
from .priority import PriorityDecision

_TEMPLATES = {
    "image-alt": (
        "Provide a meaningful text alternative for informative images, or mark "
        "decorative images appropriately. Verify on the affected control in the "
        "stored evidence."
    ),
    "form-label": (
        "Associate each form control with a visible label (or programmatically "
        "linked accessible name). Confirm with the recorded selector/evidence."
    ),
    "html-lang": (
        "Set a valid lang attribute on the document root. This is guidance from the "
        "scan rule, not a conformance certificate."
    ),
    "control-name": (
        "Ensure interactive controls expose an accessible name. Check the recorded "
        "selector against the page under test."
    ),
    "label": (
        "Provide a programmatic label for the form control referenced by the finding."
    ),
    "button-name": (
        "Give the button an accessible name that describes its action."
    ),
    "link-name": (
        "Give the link an accessible name that describes its purpose."
    ),
    "control_not_keyboard_reachable": (
        "A trusted keyboard probe could not reach a required control. Ensure the "
        "control is in the tab order and not inert for keyboard users. Verified on "
        "the offline fixture run referenced in evidence."
    ),
    "control_not_keyboard_operable": (
        "A trusted probe reached the control but could not operate it with Enter/"
        "Space as required. Ensure the control is keyboard operable without a pointer."
    ),
    "fact_without_text_alternative": (
        "Required information was not available as a text alternative under the "
        "persona constraints. Provide an accessible text equivalent for the fact."
    ),
}

_WORKFLOW = {
    "policy_denied": (
        "Workflow/diagnostic: the persona policy denied a required action. Adjust "
        "the persona capability set or choose a different persona — this is not a "
        "website remediation finding."
    ),
    "scope_denied": (
        "Workflow/diagnostic: the Scope Guard denied an action outside the approved "
        "fixture scope. This is not a website accessibility violation."
    ),
    "planner_error": (
        "Workflow/diagnostic: the AI planner failed or returned an unusable reply. "
        "Inspect planner diagnostics; do not treat this as a site defect."
    ),
}


@dataclass(frozen=True)
class Recommendation:
    recommendation_id: str
    category: str
    group_id: str | None
    title: str
    guidance: str
    verified_facts: tuple[str, ...]
    general_guidance: bool
    evidence_refs: tuple[str, ...]
    related_run_ids: tuple[str, ...]


def _template_for(rule_id: str) -> str | None:
    if rule_id in _TEMPLATES:
        return _TEMPLATES[rule_id]
    # axe rule ids often match short names above
    short = rule_id.split(".")[-1]
    return _TEMPLATES.get(short)


def build_recommendations(
    groups: list[FindingGroup],
    findings_by_id: dict[str, NormalizedFinding],
    priorities: list[PriorityDecision],
    outcome_counts: dict[str, int],
) -> list[Recommendation]:
    priority_by_group = {item.group_id: item for item in priorities}
    recommendations: list[Recommendation] = []
    index = 0

    for group in groups:
        index += 1
        members = [
            findings_by_id[member_id]
            for member_id in group.member_ids
            if member_id in findings_by_id
        ]
        evidence = tuple(
            ref for member in members for ref in member.evidence_refs
        )[:12]
        runs = tuple(sorted({member.source_run_id for member in members}))
        template = _template_for(group.rule_id)
        priority = priority_by_group.get(group.group_id)
        facts = (
            f"group={group.group_id}",
            f"engine={group.engine}",
            f"rule={group.rule_id}",
            f"members={group.member_count}",
            f"priority={priority.priority if priority else 'unassigned'}",
        )
        if template is None:
            guidance = (
                "No reviewed remediation template for this rule/barrier. Manual "
                "inspection of the referenced evidence is required. Do not treat "
                "planner claims as observations."
            )
            general = True
        else:
            guidance = (
                f"{template} This recommendation is evidence-grounded guidance, "
                "not a guarantee of WCAG conformance."
            )
            general = False
        recommendations.append(
            Recommendation(
                recommendation_id=f"rec_{index:04d}",
                category="site_remediation" if group.kind in {
                    "scan_issue", "task_barrier"
                } else "other",
                group_id=group.group_id,
                title=group.representative_title[:200],
                guidance=guidance,
                verified_facts=facts,
                general_guidance=general,
                evidence_refs=evidence,
                related_run_ids=runs,
            )
        )

    for status, template in _WORKFLOW.items():
        count = int(outcome_counts.get(status, 0) or 0)
        if count <= 0:
            continue
        index += 1
        recommendations.append(
            Recommendation(
                recommendation_id=f"rec_{index:04d}",
                category="workflow_diagnostic",
                group_id=None,
                title=f"{status} ({count})",
                guidance=template,
                verified_facts=(f"outcome_count.{status}={count}",),
                general_guidance=False,
                evidence_refs=(),
                related_run_ids=(),
            )
        )

    recommendations.sort(key=lambda item: item.recommendation_id)
    return recommendations
