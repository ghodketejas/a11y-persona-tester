"""Very small SQLite storage layer for scan history."""
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


def _connect():
    path = Path(os.getenv("DATABASE_PATH", "scan_results.db"))
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE IF NOT EXISTS scans (
      id TEXT PRIMARY KEY,
      created_at TEXT NOT NULL,
      url TEXT NOT NULL,
      issue_count INTEGER NOT NULL,
      document TEXT NOT NULL
    )""")
    return conn


def save_scan(result: dict) -> dict:
    result["id"] = uuid4().hex
    result["created_at"] = datetime.now(timezone.utc).isoformat()
    with _connect() as conn:
        conn.execute(
            "INSERT INTO scans(id, created_at, url, issue_count, document) VALUES(?,?,?,?,?)",
            (result["id"], result["created_at"], result["url"], len(result["issues"]), json.dumps(result)),
        )
    return result


def get_scan(scan_id: str):
    with _connect() as conn:
        row = conn.execute("SELECT document FROM scans WHERE id=?", (scan_id,)).fetchone()
    return json.loads(row["document"]) if row else None


def list_scans(limit: int = 30):
    with _connect() as conn:
        rows = conn.execute(
            "SELECT id, created_at, url, issue_count FROM scans ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(row) for row in rows]
