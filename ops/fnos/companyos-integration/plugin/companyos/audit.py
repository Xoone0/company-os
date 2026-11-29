"""Append-only, hash-chained audit log.

Every decision (allow or deny) is recorded before/after the backend call.
The log never contains credentials, tokens, or full business payloads:
callers pass a digest and a short summary only.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import time
from pathlib import Path
from typing import Optional, Tuple

GENESIS = "0" * 64


def _canonical(obj: dict) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def audit_path() -> Path:
    return Path(os.environ.get(
        "COMPANYOS_AUDIT",
        str(Path(os.environ.get("COMPANYOS_STATE_DIR", "/opt/data/var/companyos")) / "audit.jsonl"),
    ))


class AuditLog:
    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path or audit_path())
        self.head_path = self.path.with_suffix(self.path.suffix + ".head")
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _head(self) -> Tuple[int, str]:
        if not self.head_path.exists():
            return 0, GENESIS
        try:
            data = json.loads(self.head_path.read_text(encoding="utf-8"))
            return int(data["seq"]), str(data["hash"])
        except Exception:
            return 0, GENESIS

    def append(self, event: str, **fields) -> dict:
        lock_path = self.path.with_suffix(self.path.suffix + ".lock")
        fd = os.open(lock_path, os.O_WRONLY | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            seq, prev = self._head()
            record = {
                "seq": seq + 1,
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "event": event,
                **fields,
                "prev_hash": prev,
            }
            record["hash"] = hashlib.sha256((prev + _canonical(record)).encode("utf-8")).hexdigest()
            with open(self.path, "a", encoding="utf-8") as fh:
                fh.write(_canonical(record) + "\n")
                fh.flush()
                os.fsync(fh.fileno())
            tmp = self.head_path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"seq": record["seq"], "hash": record["hash"]}), encoding="utf-8")
            os.replace(tmp, self.head_path)
            return record
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)

    def verify(self) -> dict:
        if not self.path.exists():
            return {"ok": True, "records": 0, "reason": "empty"}
        prev = GENESIS
        count = 0
        try:
            with open(self.path, encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    rec = json.loads(line)
                    body = {k: v for k, v in rec.items() if k != "hash"}
                    if body.get("prev_hash") != prev:
                        return {"ok": False, "records": count, "reason": "prev_hash_mismatch", "at": rec.get("seq")}
                    expect = hashlib.sha256((prev + _canonical(body)).encode("utf-8")).hexdigest()
                    if expect != rec.get("hash"):
                        return {"ok": False, "records": count, "reason": "hash_mismatch", "at": rec.get("seq")}
                    if int(rec.get("seq", 0)) != count + 1:
                        return {"ok": False, "records": count, "reason": "sequence_gap", "at": rec.get("seq")}
                    prev = rec["hash"]
                    count += 1
        except Exception as exc:
            return {"ok": False, "records": count, "reason": "unreadable", "error": type(exc).__name__}
        head_seq, head_hash = self._head()
        if (head_seq, head_hash) != (count, prev):
            return {"ok": False, "records": count, "reason": "head_mismatch"}
        return {"ok": True, "records": count, "head": prev[:16]}


def record(event: str, **fields) -> None:
    AuditLog().append(event, **fields)
