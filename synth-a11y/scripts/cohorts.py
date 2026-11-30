"""Fixed cohorts for the offline Checkpoint 9 harness.

Adaptive HTML matches the three cases in ``tests/test_ai_planner.py``. Those
variants stay out of the baseline 21.
"""
from __future__ import annotations

from app.tasks.fixtures import FIXTURE_SITES, FixturePage, FixtureSite

BASELINE_TASKS = (
    "nav-contact-accessible",
    "nav-contact-inaccessible",
    "form-request-accessible",
    "form-request-inaccessible",
    "info-hours-accessible",
    "info-hours-inaccessible",
    "info-hours-missing-information",
)
BASELINE_PERSONAS = ("keyboard", "screen_reader", "low_vision")

_NAME_FIELD = (
    '<p><label for="full-name">Full name</label> '
    '<input id="full-name" name="full-name" type="text" autocomplete="off"></p>'
)
_EMAIL_FIELD = (
    '<p><label for="email">Email</label> '
    '<input id="email" name="email" type="email" autocomplete="off"></p>'
)


def _form_html() -> str:
    return FIXTURE_SITES["form-accessible"].pages[0].html


def _nav_html() -> str:
    return FIXTURE_SITES["nav-accessible"].pages[0].html


def reordered_form_html() -> str:
    """Email field before the name field. Both controls stay native."""
    return _form_html().replace(_NAME_FIELD, "@@NAME@@").replace(_EMAIL_FIELD, _NAME_FIELD).replace(
        "@@NAME@@", _EMAIL_FIELD
    )


def relabelled_submit_html() -> str:
    """Submit control keeps its element type and changes only its visible name."""
    return _form_html().replace(">Send request<", ">Submit card request<")


def renamed_link_html() -> str:
    """Contact stays an anchor. The visible name is no longer exactly Contact."""
    return _nav_html().replace(">Contact</a>", ">Contact us</a>")


ADAPTIVE_CASES = (
    ("reordered_fields", "form-request-accessible", "form-accessible", reordered_form_html),
    ("relabelled_submit", "form-request-accessible", "form-accessible", relabelled_submit_html),
    ("renamed_link", "nav-contact-accessible", "nav-accessible", renamed_link_html),
)


def variant_site(fixture_id: str, html: str) -> FixtureSite:
    """Same approved paths as the reviewed fixture, with the first page replaced."""
    site = FIXTURE_SITES[fixture_id]
    first = site.pages[0]
    pages = (FixturePage(first.path, first.page_id, html),) + site.pages[1:]
    return FixtureSite(site.fixture_id, pages, site.probes)
