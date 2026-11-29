"""Conservative WCAG tag mapping for axe-core rule tags.

Only maps tags that axe documents as WCAG-related. Does not invent criteria,
claim exhaustive coverage, or imply certification.
"""
from __future__ import annotations

import re

# Tag sets that axe-core 4.x commonly attaches to rules. Presence of a tag on
# the installed engine is recorded at runtime; this list documents what we
# attempt to interpret.
SUPPORTED_WCAG_TAG_SETS = (
    "wcag2a",
    "wcag2aa",
    "wcag2aaa",
    "wcag21a",
    "wcag21aa",
    "wcag21aaa",
    "wcag22a",
    "wcag22aa",
    "wcag22aaa",
)

# axe criterion tags look like wcag111 / wcag143 / wcag1410 (not invented here).
_CRITERION_RE = re.compile(r"^wcag(\d)(\d)(\d+)$", re.IGNORECASE)
# Level/version tags like wcag2a, wcag21aa, wcag22aaa.
_LEVEL_RE = re.compile(r"^wcag(\d+)(a{1,3})$", re.IGNORECASE)

# Best-practice / non-WCAG axe tags we explicitly separate from criteria.
NON_CRITERION_TAGS = frozenset({
    "best-practice",
    "experimental",
    "deprecated",
})


def supported_wcag_tag_sets() -> list[str]:
    return list(SUPPORTED_WCAG_TAG_SETS)


def _format_criterion(digits: str) -> str:
    """Turn axe wcag111 style digits into 1.1.1."""
    if len(digits) == 3:
        return f"{digits[0]}.{digits[1]}.{digits[2]}"
    if len(digits) == 4:
        rest = digits[2:]
        return f"{digits[0]}.{digits[1]}.{rest}"
    return digits


def map_axe_tags_to_wcag(tags: list[str] | None) -> dict:
    """Map axe rule tags to criterion identifiers and levels where supported.

    Returns a structured mapping with provenance. Unknown tags are listed but
    never invented into fake WCAG IDs.
    """
    tags = list(tags or [])
    criteria: list[str] = []
    levels: list[str] = []
    versions: list[str] = []
    categories: list[str] = []
    other: list[str] = []

    for tag in tags:
        lower = tag.lower()
        if lower.startswith("cat."):
            categories.append(tag)
            continue
        if lower in NON_CRITERION_TAGS:
            other.append(tag)
            continue
        level_match = _LEVEL_RE.match(lower)
        if level_match and lower in {t.lower() for t in SUPPORTED_WCAG_TAG_SETS}:
            ver, level = level_match.groups()
            version_label = {"2": "2.0", "21": "2.1", "22": "2.2"}.get(ver, ver)
            versions.append(version_label)
            levels.append(level.upper())
            continue
        crit_match = _CRITERION_RE.match(lower)
        if crit_match:
            criteria.append(_format_criterion("".join(crit_match.groups())))
            continue
        if lower.startswith("wcag"):
            other.append(tag)
            continue
        other.append(tag)

    # Deduplicate while preserving order.
    def uniq(items: list[str]) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for item in items:
            if item not in seen:
                seen.add(item)
                out.append(item)
        return out

    return {
        "criteria": uniq(criteria),
        "levels": uniq(levels),
        "versions": uniq(versions),
        "categories": uniq(categories),
        "other_tags": uniq(other),
        "is_best_practice": "best-practice" in {t.lower() for t in tags},
        "is_wcag_related": bool(criteria or levels),
        "mapping_note": (
            "Mapped from axe-core rule tags only; not exhaustive WCAG coverage "
            "and not a conformance claim."
        ),
    }
