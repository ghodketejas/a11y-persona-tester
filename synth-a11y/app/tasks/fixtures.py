"""Reviewed synthetic task fixtures served from memory (no network, no files at run time).

Each fixture is a tiny, self-contained site (inline CSS/JS only). The browser
receives these pages through a fully intercepted synthetic origin; nothing is
fetched from a real network. ``ProbeRole`` selectors below are *trusted*
implementation detail used only by post-run verification. They are never part
of a task definition and are never exposed to a planner or persona.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Mapping

from .models import SYNTHETIC_ORIGIN
from .urls import UrlRejected, canonicalize_url

TASK_FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures" / "tasks"


class ProbeRole(str, Enum):
    NAVIGATION_TARGET = "navigation_target"
    FORM_SUBMIT = "form_submit"
    FORM_STATUS = "form_status"
    FORM_FIELD_FULL_NAME = "form_field_full_name"
    FORM_FIELD_EMAIL = "form_field_email"
    FACT_CONTAINER = "fact_container"


@dataclass(frozen=True)
class FixturePage:
    path: str
    page_id: str
    html: str


@dataclass(frozen=True)
class FixtureSite:
    """An immutable in-memory site. Only these exact paths can be served."""

    fixture_id: str
    pages: tuple[FixturePage, ...]
    probes: Mapping[ProbeRole, str] = field(default_factory=dict)

    def page_for_path(self, path: str) -> FixturePage | None:
        return next((page for page in self.pages if page.path == path), None)

    def paths(self) -> tuple[str, ...]:
        return tuple(page.path for page in self.pages)

    def page_id_for_url(self, url: object) -> str | None:
        """Fixture page id for an exact synthetic-origin URL, else None."""
        try:
            canonical = canonicalize_url(url)
            origin = canonicalize_url(SYNTHETIC_ORIGIN).origin
        except UrlRejected:
            return None
        if canonical.origin != origin or canonical.has_query:
            return None
        page = self.page_for_path(canonical.path)
        return page.page_id if page else None


def _load_page(fixture_id: str, filename: str, page_id: str) -> FixturePage:
    html = (TASK_FIXTURES_DIR / fixture_id / filename).read_text(encoding="utf-8")
    return FixturePage(path=f"/{fixture_id}/{filename}", page_id=page_id, html=html)


def _nav_site(fixture_id: str, nav_selector: str) -> FixtureSite:
    return FixtureSite(
        fixture_id=fixture_id,
        pages=(
            _load_page(fixture_id, "index.html", "home"),
            _load_page(fixture_id, "contact.html", "contact"),
        ),
        probes={ProbeRole.NAVIGATION_TARGET: nav_selector},
    )


def _form_site(fixture_id: str) -> FixtureSite:
    return FixtureSite(
        fixture_id=fixture_id,
        pages=(_load_page(fixture_id, "index.html", "index"),),
        probes={
            ProbeRole.FORM_SUBMIT: "#send-request",
            ProbeRole.FORM_STATUS: "#form-status",
            ProbeRole.FORM_FIELD_FULL_NAME: "#full-name",
            ProbeRole.FORM_FIELD_EMAIL: "#email",
        },
    )


def _info_site(fixture_id: str) -> FixtureSite:
    return FixtureSite(
        fixture_id=fixture_id,
        pages=(_load_page(fixture_id, "index.html", "index"),),
        probes={ProbeRole.FACT_CONTAINER: "#weekend-hours"},
    )


def _build_registry() -> dict[str, FixtureSite]:
    sites = [
        _nav_site("nav-accessible", "a[href$='contact.html']"),
        _nav_site("nav-inaccessible", "#nav-contact"),
        _form_site("form-accessible"),
        _form_site("form-inaccessible"),
        _info_site("info-accessible"),
        _info_site("info-inaccessible"),
        _info_site("info-missing"),
    ]
    return {site.fixture_id: site for site in sites}


FIXTURE_SITES: dict[str, FixtureSite] = _build_registry()


def is_task_fixture_id(value: object) -> bool:
    return isinstance(value, str) and value in FIXTURE_SITES


def get_fixture_site(fixture_id: str) -> FixtureSite | None:
    return FIXTURE_SITES.get(fixture_id)


def list_fixture_ids() -> list[str]:
    return sorted(FIXTURE_SITES)
