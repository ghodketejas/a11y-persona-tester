"""Very small SQLite storage layer for scan history and persona library."""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

if TYPE_CHECKING:
    from .personas.schema import PersonaProfile


def _connect():
    path = Path(os.getenv("DATABASE_PATH", "scan_results.db"))
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE IF NOT EXISTS scans (
      id TEXT PRIMARY KEY,
      created_at TEXT NOT NULL,
      url TEXT NOT NULL,
      issue_count INTEGER NOT NULL,
      document TEXT NOT NULL
    )""")
    # Additive Checkpoint 4 table — never drops or resets existing scans.
    conn.execute("""CREATE TABLE IF NOT EXISTS personas (
      id TEXT PRIMARY KEY,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      provenance TEXT NOT NULL,
      status TEXT NOT NULL,
      base_profile_id TEXT NOT NULL,
      document TEXT NOT NULL
    )""")
    # Additive Checkpoint 5 table — deterministic task runs, separate from scans.
    conn.execute("""CREATE TABLE IF NOT EXISTS task_runs (
      id TEXT PRIMARY KEY,
      created_at TEXT NOT NULL,
      task_id TEXT NOT NULL,
      persona_id TEXT NOT NULL,
      status TEXT NOT NULL,
      document TEXT NOT NULL
    )""")
    # Additive Checkpoint 7 table — immutable results-report snapshots.
    conn.execute("""CREATE TABLE IF NOT EXISTS results_reports (
      id TEXT PRIMARY KEY,
      created_at TEXT NOT NULL,
      document TEXT NOT NULL
    )""")
    return conn


def save_results_report_document(report_id: str, created_at: str, document: str) -> None:
    """Insert a frozen results report. Existing reports are never overwritten."""
    conn = _connect()
    try:
        conn.execute(
            "INSERT INTO results_reports(id, created_at, document) VALUES(?,?,?)",
            (report_id, created_at, document),
        )
        conn.commit()
    finally:
        conn.close()


def get_results_report_document(report_id: str) -> str | None:
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT document FROM results_reports WHERE id=?", (report_id,)
        ).fetchone()
    finally:
        conn.close()
    return row["document"] if row else None


def list_results_report_documents(limit: int) -> list[dict[str, str]]:
    """Newest saved reports, bounded by the caller. Rows stay in the database."""
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT id, created_at, document FROM results_reports "
            "ORDER BY created_at DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
    finally:
        conn.close()
    return [
        {"id": row["id"], "created_at": row["created_at"], "document": row["document"]}
        for row in rows
    ]


def save_task_run_document(
    run_id: str, created_at: str, task_id: str, persona_id: str, status: str, document: str
) -> None:
    """Insert a validated task-run document. Existing runs are never overwritten."""
    conn = _connect()
    try:
        conn.execute(
            "INSERT INTO task_runs(id, created_at, task_id, persona_id, status, document) "
            "VALUES(?,?,?,?,?,?)",
            (run_id, created_at, task_id, persona_id, status, document),
        )
        conn.commit()
    finally:
        conn.close()


def get_task_run_document(run_id: str) -> str | None:
    conn = _connect()
    try:
        row = conn.execute("SELECT document FROM task_runs WHERE id=?", (run_id,)).fetchone()
    finally:
        conn.close()
    return row["document"] if row else None


def list_task_run_documents(limit: int = 30) -> list[str]:
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT document FROM task_runs ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
    finally:
        conn.close()
    return [row["document"] for row in rows]


def save_scan(result: dict) -> dict:
    # Preserve scanner-assigned ids so evidence paths stay associated with the report.
    result["id"] = result.get("id") or uuid4().hex
    result["created_at"] = datetime.now(timezone.utc).isoformat()
    conn = _connect()
    try:
        conn.execute(
            "INSERT INTO scans(id, created_at, url, issue_count, document) VALUES(?,?,?,?,?)",
            (result["id"], result["created_at"], result["url"], len(result["issues"]), json.dumps(result)),
        )
        conn.commit()
    finally:
        conn.close()
    return result


def get_scan(scan_id: str):
    conn = _connect()
    try:
        row = conn.execute("SELECT document FROM scans WHERE id=?", (scan_id,)).fetchone()
    finally:
        conn.close()
    return json.loads(row["document"]) if row else None


def list_scans(limit: int = 30):
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT id, created_at, url, issue_count FROM scans ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
    finally:
        conn.close()
    return [dict(row) for row in rows]


def save_persona_profile(profile: PersonaProfile) -> PersonaProfile:
    """Insert or replace a custom/generated persona document."""
    from .personas.builtins import BUILTIN_PROFILES
    from .personas.policy import validate_profile_invariants
    from .personas.schema import PersonaProfile as _PersonaProfile
    from .personas.schema import Provenance

    if not isinstance(profile, _PersonaProfile):
        raise TypeError("profile must be a PersonaProfile")
    if profile.id in BUILTIN_PROFILES:
        raise ValueError("Refusing to overwrite a built-in persona id")
    if profile.provenance == Provenance.BUILT_IN:
        raise ValueError("Refusing to persist built_in provenance to the library table")
    validate_profile_invariants(profile)
    document = profile.model_dump(mode="json")
    conn = _connect()
    try:
        conn.execute(
            """INSERT INTO personas(
                id, created_at, updated_at, provenance, status, base_profile_id, document
            ) VALUES(?,?,?,?,?,?,?)
            ON CONFLICT(id) DO UPDATE SET
                updated_at=excluded.updated_at,
                provenance=excluded.provenance,
                status=excluded.status,
                base_profile_id=excluded.base_profile_id,
                document=excluded.document
            """,
            (
                profile.id,
                profile.created_at or datetime.now(timezone.utc).isoformat(),
                profile.updated_at or datetime.now(timezone.utc).isoformat(),
                profile.provenance.value,
                profile.review_status.value,
                profile.base_profile_id.value,
                json.dumps(document),
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return profile


def _load_validated_persona(document: str):
    """Parse + invariant-check a stored persona. Invalid/escalating rows are dropped."""
    from .personas.builtins import BUILTIN_PROFILES
    from .personas.policy import validate_profile_invariants
    from .personas.schema import PersonaProfile as _PersonaProfile

    try:
        profile = _PersonaProfile.model_validate(json.loads(document))
    except (TypeError, ValueError, json.JSONDecodeError):
        return None
    if profile.id in BUILTIN_PROFILES:
        return None
    try:
        validate_profile_invariants(profile)
    except ValueError:
        return None
    return profile


def get_persona_profile(persona_id: str) -> PersonaProfile | None:
    from .personas.builtins import BUILTIN_PROFILES

    if persona_id in BUILTIN_PROFILES:
        return None
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT document FROM personas WHERE id=?", (persona_id,)
        ).fetchone()
    finally:
        conn.close()
    if not row:
        return None
    return _load_validated_persona(row["document"])


def list_persona_profiles(include_discarded: bool = False) -> list[PersonaProfile]:
    conn = _connect()
    try:
        if include_discarded:
            rows = conn.execute(
                "SELECT document FROM personas ORDER BY created_at DESC"
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT document FROM personas WHERE status != ? ORDER BY created_at DESC",
                ("discarded",),
            ).fetchall()
    finally:
        conn.close()
    profiles = []
    for row in rows:
        profile = _load_validated_persona(row["document"])
        if profile is not None:
            profiles.append(profile)
    return profiles
