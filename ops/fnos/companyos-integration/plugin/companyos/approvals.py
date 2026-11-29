"""Two-phase write approvals: request -> explicit approval -> single execution.

An approval is bound to actor, session, system, operation, resource and a
SHA-256 digest of the exact parameters. Execution claims the row atomically so
a replay or a concurrent double-call cannot reach the backend twice.
"""
from __future__ import annotations

import json
import os
import secrets
import sqlite3
import time
from pathlib import Path
from typing import Optional

DEFAULT_TTL = 600.0


def state_dir() -> Path:
    p = Path(os.environ.get("COMPANYOS_STATE_DIR", "/opt/data/var/companyos"))
    p.mkdir(parents=True, exist_ok=True)
    return p


def digest_payload(system: str, operation: str, params: dict) -> str:
    import hashlib
    body = json.dumps({"system": system, "operation": operation, "params": params},
                      ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


class ApprovalStore:
    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path or (state_dir() / "approvals.db"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=10000")
        return conn

    def _init(self) -> None:
        with self._conn() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS approvals (
                    approval_id TEXT PRIMARY KEY,
                    actor TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    system TEXT NOT NULL,
                    operation TEXT NOT NULL,
                    resource TEXT NOT NULL,
                    payload_digest TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    approved_by TEXT,
                    approved_at REAL,
                    executed_at REAL,
                    result_code TEXT
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_status ON approvals(status, expires_at)")

    def create(self, *, actor: str, session_id: str, system: str, operation: str,
               resource: str, payload_digest: str, summary: str,
               ttl_seconds: float = DEFAULT_TTL) -> dict:
        now = time.time()
        approval_id = "ap_" + secrets.token_hex(10)
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO approvals (approval_id, actor, session_id, system, operation, resource,"
                " payload_digest, summary, status, created_at, expires_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (approval_id, actor, session_id, system, operation, resource, payload_digest,
                 summary, "pending", now, now + float(ttl_seconds)),
            )
        return self.get(approval_id)

    def get(self, approval_id: str) -> dict:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM approvals WHERE approval_id=?", (approval_id,)).fetchone()
        if not row:
            raise KeyError("approval_not_found")
        return dict(row)

    def approve(self, approval_id: str, approver: str, session_id: str) -> dict:
        now = time.time()
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM approvals WHERE approval_id=?", (approval_id,)).fetchone()
            if not row:
                raise ValueError("approval_not_found")
            if row["status"] != "pending":
                raise ValueError("approval_not_pending")
            if row["expires_at"] <= now:
                conn.execute("UPDATE approvals SET status='expired' WHERE approval_id=?", (approval_id,))
                raise ValueError("approval_expired")
            cur = conn.execute(
                "UPDATE approvals SET status='approved', approved_by=?, approved_at=?"
                " WHERE approval_id=? AND status='pending'",
                (approver, now, approval_id),
            )
            if cur.rowcount != 1:
                raise ValueError("approval_not_pending")
        return self.get(approval_id)

    def claim(self, approval_id: str, *, actor: str, session_id: str,
              payload_digest: str) -> dict:
        """Atomically consume an approved row; returns the row or raises."""
        now = time.time()
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM approvals WHERE approval_id=?", (approval_id,)).fetchone()
            if not row:
                raise ValueError("approval_not_found")
            if row["status"] == "executed":
                raise ValueError("approval_already_executed")
            if row["status"] == "executing":
                raise ValueError("approval_in_progress")
            if row["status"] != "approved":
                raise ValueError("approval_not_approved")
            if row["expires_at"] <= now:
                conn.execute("UPDATE approvals SET status='expired' WHERE approval_id=?", (approval_id,))
                raise ValueError("approval_expired")
            if row["actor"] != actor:
                raise ValueError("approval_actor_mismatch")
            if row["session_id"] != session_id:
                raise ValueError("approval_session_mismatch")
            if row["payload_digest"] != payload_digest:
                raise ValueError("approval_payload_mismatch")
            cur = conn.execute(
                "UPDATE approvals SET status='executing' WHERE approval_id=? AND status='approved'",
                (approval_id,),
            )
            if cur.rowcount != 1:
                raise ValueError("approval_race_lost")
        return dict(row)

    def finish(self, approval_id: str, result_code: str, ok: bool) -> None:
        status = "executed" if ok else "failed"
        with self._conn() as conn:
            conn.execute(
                "UPDATE approvals SET status=?, executed_at=?, result_code=? WHERE approval_id=?",
                (status, time.time(), result_code, approval_id),
            )

    def pending_count(self) -> int:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM approvals WHERE status IN ('pending','approved') AND expires_at>?",
                (time.time(),),
            ).fetchone()
        return int(row["n"]) if row else 0
