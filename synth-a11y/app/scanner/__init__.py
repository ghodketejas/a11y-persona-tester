"""Browser-based accessibility checks for Synth A11y.

Read-only local prototype. Never clicks or submits external forms. Restrict
input to websites you have permission to test.
"""
from __future__ import annotations

from playwright.async_api import Error as PlaywrightError, TimeoutError as PlaywrightTimeout

from ..engines import run_axe_audit, run_legacy_audit
from .browser import (
    ScanError,
    launch_browser,
    open_target_page,
    playwright_to_scan_error,
    validate_public_url,
    validate_public_url_async,
)
from .evidence import capture_evidence, new_run_id, retention_policy
from .fixtures import DEMO_ACCESSIBLE, DEMO_INACCESSIBLE, DEMO_URL, is_fixture_url, list_fixture_urls
from .keyboard import keyboard_probe
from .reflow import assess_reflow, reflow_issues_from_assessment
from .report import APP_VERSION, SCHEMA_VERSION, build_report
from .semantics import capture_semantics

__all__ = [
    "APP_VERSION",
    "DEMO_ACCESSIBLE",
    "DEMO_INACCESSIBLE",
    "DEMO_URL",
    "SCHEMA_VERSION",
    "ScanError",
    "is_fixture_url",
    "keyboard_probe",
    "list_fixture_urls",
    "retention_policy",
    "scan_site",
    "validate_public_url",
]


async def scan_site(url: str, task_target: str = "") -> dict:
    """Run the Checkpoint 3 accessibility engine against a URL or offline fixture."""
    url = url.strip()
    if not is_fixture_url(url):
        try:
            await validate_public_url_async(url)
        except ValueError as exc:
            raise ScanError(str(exc)) from exc

    run_id = new_run_id()
    try:
        async with launch_browser() as browser:
            page = await open_target_page(browser, url)
            context = page.context
            try:
                legacy = await run_legacy_audit(page)
                axe = await run_axe_audit(page)
                keyboard = await keyboard_probe(page, task_target, url=url)
                reflow = await assess_reflow(page)
                reflow_issues = reflow_issues_from_assessment(reflow)
                semantics = await capture_semantics(page)
                evidence = await capture_evidence(page, run_id, reflow=reflow)
                report = build_report(
                    url=url,
                    run_id=run_id,
                    legacy=legacy,
                    axe=axe,
                    keyboard=keyboard,
                    reflow=reflow,
                    reflow_issues=reflow_issues,
                    semantics=semantics,
                    evidence=evidence,
                )
                report["evidence_retention"] = retention_policy()
                return report
            finally:
                await context.close()
    except (PlaywrightTimeout, PlaywrightError) as exc:
        raise playwright_to_scan_error(exc) from exc
