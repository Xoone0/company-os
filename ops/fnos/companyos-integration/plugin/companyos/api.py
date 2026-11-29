"""Tool handlers: read, write-request, approve, execute, status, audit verify.

Writes never reach a backend in a single step. The execution step requires an
approval bound to the exact caller, session, operation and parameter digest,
plus an explicitly opened global write switch.
"""
from __future__ import annotations

import json
import os
import secrets
import time
from pathlib import Path
from typing import Any

from . import adapters, audit, policy, systems
from .approvals import ApprovalStore, digest_payload
from .audit import AuditLog
from .http_client import BackendError
from .identity import Identity
from .adapters.base import ParamError

TOOLS = (
    "companyos_read",
    "companyos_write_request",
    "companyos_write_approve",
    "companyos_write_execute",
    "companyos_status",
    "companyos_audit_verify",
)


def _json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False)


def _iso(ts: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(ts))


def _str(args: dict, key: str, *, max_len: int = 64) -> str:
    value = args.get(key)
    if not isinstance(value, str):
        raise ParamError("invalid_" + key)
    value = value.strip()
    if not value or len(value) > max_len:
        raise ParamError("invalid_" + key)
    return value


def _params(args: dict) -> dict:
    params = args.get("params")
    if params is None:
        return {}
    if not isinstance(params, dict):
        raise ParamError("invalid_params")
    return params


def _resource(system: str, operation: str, params: dict) -> str:
    if system == "otobo":
        if params.get("ticket_id"):
            return str(params["ticket_id"])
        query = params.get("query")
        return str((query or {}).get("Queue", "")) if isinstance(query, dict) else ""
    if system == "cordys":
        if params.get("id"):
            return str(params["id"])
        for key in ("customer", "lead", "opportunity", "contact"):
            record = params.get(key)
            if isinstance(record, dict) and record.get("name"):
                return str(record["name"])
        return ""
    return str(params.get("path", ""))


def _audit(tool: str, operation: str, ident: Identity, decision: str, reason: str, **extra) -> None:
    audit.record(
        "decision",
        tool=tool,
        operation=operation,
        actor=ident.user_id,
        role=ident.role,
        session_id=ident.session_id,
        platform=ident.platform,
        session_key=ident.session_key,
        policy_version=policy.policy_version(),
        decision=decision,
        reason=reason,
        **extra,
    )


def _deny(tool: str, ident: Identity, reason: str, **extra) -> str:
    op = str(extra.pop("operation", ""))
    _audit(tool, op, ident, "deny", reason, **extra)
    return _json({"ok": False, "error": reason, "backend_called": False})


def _check(system: str, operation: str, write: bool, tool: str, ident: Identity,
           params: dict) -> str | None:
    if system not in adapters.names():
        return _deny(tool, ident, "unknown_system", system=system, operation=operation)
    if not policy.operation_allowed(system, operation, write):
        return _deny(tool, ident, "operation_not_allowed", system=system, operation=operation)
    if not policy.system_role_allowed(system, ident.role, write):
        return _deny(tool, ident, "role_not_authorized", system=system, operation=operation)
    try:
        size = len(json.dumps(params, ensure_ascii=False).encode("utf-8"))
    except Exception:
        return _deny(tool, ident, "params_not_serializable", system=system, operation=operation)
    if size > policy.max_params_bytes(system):
        return _deny(tool, ident, "params_too_large", system=system, operation=operation)
    resource = _resource(system, operation, params)
    if resource and not policy.resource_allowed(system, resource):
        return _deny(tool, ident, "resource_out_of_scope", system=system,
                     operation=operation, resource=resource)
    return None


def _state_file(name: str) -> Path:
    return Path(os.environ.get("COMPANYOS_STATE_DIR", "/opt/data/var/companyos")) / name


def _switch_open() -> bool:
    """Env wins; otherwise a 0600 flag file lets an admin open writes without a restart."""
    if os.environ.get("COMPANYOS_WRITE_ENABLED") is not None:
        return os.environ.get("COMPANYOS_WRITE_ENABLED", "0") == "1"
    flag = _state_file("write.enabled")
    try:
        return flag.is_file() and flag.read_text(encoding="utf-8").strip() == "1"
    except Exception:
        return False


def _write_systems() -> set[str]:
    raw = os.environ.get("COMPANYOS_WRITE_SYSTEMS")
    if raw is None:
        flag = _state_file("write.systems")
        try:
            raw = flag.read_text(encoding="utf-8") if flag.is_file() else ""
        except Exception:
            raw = ""
    return {part.strip() for part in raw.split(",") if part.strip()}


def _result_code(exc: Exception) -> str:
    if isinstance(exc, ParamError):
        return exc.code
    if isinstance(exc, BackendError):
        return exc.code
    if isinstance(exc, KeyError):
        return "unknown_system"
    return "internal_error"


def companyos_read(args=None, **kwargs) -> str:
    args = args if isinstance(args, dict) else {}
    try:
        system = _str(args, "system")
        operation = _str(args, "operation")
    except ParamError as exc:
        return _json({"ok": False, "error": exc.code, "backend_called": False})
    params = _params(args)
    allowed, reason, ident = policy.authorize("companyos_read", "read")
    if not allowed:
        return _deny("companyos_read", ident, reason, system=system, operation=operation)
    denial = _check(system, operation, False, "companyos_read", ident, params)
    if denial:
        return denial
    configured = systems.missing_reason(system)
    if configured:
        return _deny("companyos_read", ident, configured, system=system, operation=operation)
    resource = _resource(system, operation, params)
    _audit("companyos_read", operation, ident, "allow", "issued", system=system, resource=resource)
    adapter = adapters.build(system)
    try:
        payload = adapter.read(operation, params)
    except Exception as exc:
        code = _result_code(exc)
        _audit("companyos_read", operation, ident, "error", code, system=system,
               resource=resource, backend_called=bool(adapter.calls))
        return _json({"ok": False, "error": code, "system": system,
                      "operation": operation, "backend_called": bool(adapter.calls)})
    if system == "wikijs" and operation == "page.search":
        prefixes = policy.system_policy("wikijs").get("resource_prefixes") or []
        items = [i for i in payload.get("items", [])
                 if not prefixes or any(str(i.get("path", "")).startswith(p) for p in prefixes)]
        payload["items"] = items
        payload["count"] = len(items)
    _audit("companyos_read", operation, ident, "allow", "executed", system=system,
           resource=resource, backend_called=True, result="ok")
    return _json({"ok": True, "system": system, "operation": operation,
                  "resource": resource, "result": payload, "backend_called": True})


def companyos_write_request(args=None, **kwargs) -> str:
    args = args if isinstance(args, dict) else {}
    try:
        system = _str(args, "system")
        operation = _str(args, "operation")
    except ParamError as exc:
        return _json({"ok": False, "error": exc.code, "backend_called": False})
    params = _params(args)
    allowed, reason, ident = policy.authorize("companyos_write_request", "write")
    if not allowed:
        return _deny("companyos_write_request", ident, reason, system=system, operation=operation)
    denial = _check(system, operation, True, "companyos_write_request", ident, params)
    if denial:
        return denial
    resource = _resource(system, operation, params)
    digest = digest_payload(system, operation, params)
    summary = "%s %s %s" % (system, operation, resource or "-")
    record = ApprovalStore().create(actor=ident.user_id, session_id=ident.session_id,
                                    system=system, operation=operation, resource=resource,
                                    payload_digest=digest, summary=summary)
    _audit("companyos_write_request", operation, ident, "allow", "approval_required",
           system=system, resource=resource, approval_id=record["approval_id"],
           payload_digest=digest[:16])
    return _json({
        "ok": True,
        "status": "approval_required",
        "approval_id": record["approval_id"],
        "system": system,
        "operation": operation,
        "resource": resource,
        "payload_digest": digest,
        "expires_at": _iso(record["expires_at"]),
        "backend_called": False,
        "next": "Call companyos_write_approve with this approval_id, then "
                "companyos_write_execute with the same system/operation/params.",
    })


def companyos_write_approve(args=None, **kwargs) -> str:
    args = args if isinstance(args, dict) else {}
    try:
        approval_id = _str(args, "approval_id", max_len=64)
    except ParamError as exc:
        return _json({"ok": False, "error": exc.code, "backend_called": False})
    allowed, reason, ident = policy.authorize("companyos_write_approve", "approve")
    if not allowed:
        return _deny("companyos_write_approve", ident, reason, approval_id=approval_id)
    store = ApprovalStore()
    try:
        record = store.get(approval_id)
    except KeyError:
        return _deny("companyos_write_approve", ident, "approval_not_found", approval_id=approval_id)
    if record["actor"] != ident.user_id:
        return _deny("companyos_write_approve", ident, "approval_actor_mismatch",
                     approval_id=approval_id)
    if os.environ.get("COMPANYOS_ALLOW_CROSS_SESSION_APPROVAL", "0") != "1" \
            and record["session_id"] != ident.session_id:
        return _deny("companyos_write_approve", ident, "approval_session_mismatch",
                     approval_id=approval_id)
    try:
        record = store.approve(approval_id, ident.user_id, ident.session_id)
    except ValueError as exc:
        return _deny("companyos_write_approve", ident, str(exc), approval_id=approval_id)
    _audit("companyos_write_approve", record["operation"], ident, "allow", "approved",
           system=record["system"], resource=record["resource"], approval_id=approval_id)
    return _json({"ok": True, "approval_id": approval_id, "status": record["status"],
                  "approved_by": record["approved_by"],
                  "summary": record["summary"], "backend_called": False})


def companyos_write_execute(args=None, **kwargs) -> str:
    args = args if isinstance(args, dict) else {}
    try:
        approval_id = _str(args, "approval_id", max_len=64)
        system = _str(args, "system")
        operation = _str(args, "operation")
    except ParamError as exc:
        return _json({"ok": False, "error": exc.code, "backend_called": False})
    params = _params(args)
    allowed, reason, ident = policy.authorize("companyos_write_execute", "write")
    if not allowed:
        return _deny("companyos_write_execute", ident, reason, system=system, operation=operation)
    if not _switch_open():
        return _deny("companyos_write_execute", ident, "write_switch_closed",
                     system=system, operation=operation, approval_id=approval_id)
    if system not in _write_systems():
        return _deny("companyos_write_execute", ident, "write_system_disabled",
                     system=system, operation=operation, approval_id=approval_id)
    denial = _check(system, operation, True, "companyos_write_execute", ident, params)
    if denial:
        return denial
    digest = digest_payload(system, operation, params)
    store = ApprovalStore()
    try:
        record = store.get(approval_id)
        if (record["system"], record["operation"]) != (system, operation):
            raise ValueError("approval_target_mismatch")
        record = store.claim(approval_id, actor=ident.user_id, session_id=ident.session_id,
                             payload_digest=digest)
    except KeyError:
        return _deny("companyos_write_execute", ident, "approval_not_found", approval_id=approval_id)
    except ValueError as exc:
        return _deny("companyos_write_execute", ident, str(exc), approval_id=approval_id,
                     system=system, operation=operation)
    resource = record["resource"]
    _audit("companyos_write_execute", operation, ident, "allow", "claimed",
           system=system, resource=resource, approval_id=approval_id, payload_digest=digest[:16])
    adapter = adapters.build(system)
    try:
        payload = adapter.write(operation, params)
    except Exception as exc:
        code = _result_code(exc)
        store.finish(approval_id, code, ok=False)
        _audit("companyos_write_execute", operation, ident, "error", code, system=system,
               resource=resource, approval_id=approval_id, backend_called=bool(adapter.calls))
        return _json({"ok": False, "error": code, "system": system, "operation": operation,
                      "approval_id": approval_id, "backend_called": bool(adapter.calls)})
    store.finish(approval_id, "ok", ok=True)
    _audit("companyos_write_execute", operation, ident, "allow", "executed", system=system,
           resource=resource, approval_id=approval_id, backend_called=True, result="ok")
    return _json({"ok": True, "system": system, "operation": operation, "resource": resource,
                  "approval_id": approval_id, "result": payload, "backend_called": True})


def companyos_status(args=None, **kwargs) -> str:
    allowed, reason, ident = policy.authorize("companyos_status", "read")
    if not allowed:
        return _deny("companyos_status", ident, reason, operation="read")
    request_id = "req-" + secrets.token_hex(8)
    _audit("companyos_status", "read", ident, "allow", "executed", backend_called=False, result="ok", request_id=request_id)
    log = AuditLog()
    chain = log.verify()
    return _json({
        "ok": True,
        "request_id": request_id,
        "policy_version": policy.policy_version(),
        "write_switch": "open" if _switch_open() else "closed",
        "write_systems": sorted(_write_systems()),
        "systems": {name: {**info, "write_enabled": name in _write_systems()}
                    for name, info in systems.summary().items()},
        "pending_approvals": ApprovalStore().pending_count(),
        "audit": {"ok": chain["ok"], "records": chain.get("records", 0)},
        "writes_are_two_phase": True,
    })


def companyos_audit_verify(args=None, **kwargs) -> str:
    args = args if isinstance(args, dict) else {}
    limit = args.get("limit")
    allowed, reason, ident = policy.authorize("companyos_audit_verify", "audit")
    if not allowed:
        return _deny("companyos_audit_verify", ident, reason, operation="audit")
    request_id = "req-" + secrets.token_hex(8)
    _audit("companyos_audit_verify", "audit", ident, "allow", "executed", backend_called=False, result="ok", request_id=request_id)
    result = AuditLog().verify()
    if isinstance(limit, int) and limit > 0:
        result["recent"] = _recent(limit)
    return _json({"ok": result["ok"], "request_id": request_id, **result})


def _recent(limit: int) -> list[dict]:
    path = audit.audit_path()
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").strip().splitlines()[-max(1, min(limit, 50)):]
    out = []
    for line in lines:
        try:
            rec = json.loads(line)
        except Exception:
            continue
        out.append({k: rec.get(k) for k in ("seq", "ts", "tool", "operation", "decision",
                                            "reason", "actor", "approval_id") if k in rec})
    return out
