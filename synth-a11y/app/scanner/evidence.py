"""Bounded local evidence capture with safe path handling."""
from __future__ import annotations

import os
import re
from pathlib import Path
from uuid import uuid4

from playwright.async_api import Page, Error as PlaywrightError

_SAFE_ID = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
_MAX_SCREENSHOTS = 6
_MAX_BYTES = 2_500_000
# These messages contain no paths. Anything else is replaced so a failed
# screenshot cannot echo a local directory, a username, or a secret.
_SAFE_VALUE_ERRORS = frozenset({
    "Evidence path escapes storage root",
    "Invalid evidence run id",
    "Invalid evidence identifiers",
    "Invalid evidence file name",
})


def evidence_root() -> Path:
    return Path(os.getenv("EVIDENCE_DIR", "evidence")).resolve()


def client_safe_detail(exc: BaseException) -> str:
    """A short reason safe to store in a scan report. Never the raw exception text."""
    if isinstance(exc, ValueError) and str(exc) in _SAFE_VALUE_ERRORS:
        return str(exc)
    if isinstance(exc, OSError):
        return "Evidence file could not be written"
    return "Evidence capture failed"


def is_safe_id(value: str) -> bool:
    return bool(_SAFE_ID.fullmatch(value or ""))


def _assert_under_storage(path: Path, storage: Path, expected_parts: tuple[str, ...]) -> Path:
    """Resolve path and require it stays under storage with an exact relative layout.

    This rejects symlink escapes: if a run directory or file symlink points outside
    the configured evidence root, resolve() leaves storage and relative_to fails,
    or the relative parts no longer match run_id/evidence_id.png.
    """
    storage_real = storage.resolve()
    path_real = path.resolve()
    try:
        relative = path_real.relative_to(storage_real)
    except ValueError as exc:
        raise ValueError("Evidence path escapes storage root") from exc
    if relative.parts != expected_parts:
        raise ValueError("Evidence path escapes storage root")
    return path_real


def ensure_run_dir(run_id: str) -> Path:
    if not _SAFE_ID.fullmatch(run_id):
        raise ValueError("Invalid evidence run id")
    storage = evidence_root()
    path = storage / run_id
    path.mkdir(parents=True, exist_ok=True)
    return _assert_under_storage(path, storage, (run_id,))


def safe_evidence_path(run_id: str, evidence_id: str) -> Path:
    """Resolve a path under the evidence root; reject traversal and symlink escapes."""
    if not _SAFE_ID.fullmatch(run_id) or not _SAFE_ID.fullmatch(evidence_id):
        raise ValueError("Invalid evidence identifiers")
    storage = evidence_root()
    candidate = storage / run_id / f"{evidence_id}.png"
    real = _assert_under_storage(candidate, storage, (run_id, f"{evidence_id}.png"))
    if real.suffix.lower() != ".png" or real.name != f"{evidence_id}.png":
        raise ValueError("Invalid evidence file name")
    return real


async def _shot(page: Page, run_dir: Path, evidence_id: str, full_page: bool = False) -> dict | None:
    if not _SAFE_ID.fullmatch(evidence_id):
        return None
    # Write under the already-validated run directory; re-check after write target resolve.
    storage = evidence_root()
    path = run_dir / f"{evidence_id}.png"
    try:
        _assert_under_storage(path, storage, (run_dir.name, f"{evidence_id}.png"))
        await page.screenshot(path=str(path), full_page=full_page, type="png")
        size = path.stat().st_size
        if size > _MAX_BYTES:
            path.unlink(missing_ok=True)
            return {
                "id": evidence_id,
                "status": "skipped",
                "reason": "screenshot exceeded size limit",
                "rel_path": None,
            }
        return {
            "id": evidence_id,
            "status": "captured",
            "engine": "playwright-screenshot",
            "rel_path": f"{run_dir.name}/{evidence_id}.png",
            "content_type": "image/png",
            "bytes": size,
        }
    except (PlaywrightError, OSError, ValueError) as exc:
        return {
            "id": evidence_id,
            "status": "error",
            "reason": client_safe_detail(exc),
            "rel_path": None,
        }


async def capture_evidence(page: Page, run_id: str, reflow: dict | None = None) -> list[dict]:
    """Capture a bounded set of screenshots associated with the scan run."""
    items: list[dict] = []
    try:
        run_dir = ensure_run_dir(run_id)
    except (OSError, ValueError) as exc:
        return [{
            "id": "evidence-root",
            "status": "error",
            "reason": client_safe_detail(exc),
            "rel_path": None,
        }]

    overview = await _shot(page, run_dir, "overview")
    if overview:
        items.append(overview)

    if reflow and (reflow.get("wcag_reflow_320") or {}).get("horizontal_overflow"):
        try:
            await page.set_viewport_size({"width": 320, "height": 800})
            await page.wait_for_timeout(100)
            shot = await _shot(page, run_dir, "reflow-320")
            if shot:
                items.append(shot)
            await page.set_viewport_size({"width": 1280, "height": 800})
        except PlaywrightError as exc:
            items.append({
                "id": "reflow-320",
                "status": "error",
                "reason": client_safe_detail(exc),
                "rel_path": None,
            })

    return items[:_MAX_SCREENSHOTS]


def new_run_id() -> str:
    return uuid4().hex


def retention_policy() -> dict:
    return {
        "location": "local only under EVIDENCE_DIR (default ./evidence)",
        "gitignored": True,
        "max_screenshots_per_scan": _MAX_SCREENSHOTS,
        "max_bytes_per_file": _MAX_BYTES,
        "cleanup": "Delete evidence/<run_id>/ manually when no longer needed.",
        "privacy": (
            "Do not capture sensitive form values. Evidence is not sent to Gemini. "
            "Absolute local paths are never exposed in API responses."
        ),
    }
