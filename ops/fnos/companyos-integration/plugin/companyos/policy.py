"""Policy loading, role resolution and grant checks (fail closed)."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Optional

from .identity import Identity, current_identity
from .paths import config_file

_DEFAULT = config_file("policy.json")


def policy_path() -> Path:
    return Path(os.environ.get("COMPANYOS_POLICY", str(_DEFAULT)))


def load_policy() -> dict:
    with open(policy_path(), encoding="utf-8") as fh:
        return json.load(fh)


def policy_version() -> str:
    return hashlib.sha256(policy_path().read_bytes()).hexdigest()[:16]


def system_policy(system: str) -> dict:
    return (load_policy().get("systems") or {}).get(system) or {}


def resolve(identity: Optional[Identity] = None) -> Identity:
    ident = identity or current_identity()
    role = str((load_policy().get("users") or {}).get(ident.user_id, ""))
    return Identity(ident.user_id, ident.session_id, ident.session_key, ident.platform, role)


def authorize(tool: str, operation: str) -> tuple[bool, str, Identity]:
    """Return (allowed, reason, identity). Unknown tool/op/role denies."""
    ident = resolve()
    if not ident.user_id:
        return False, "missing_identity", ident
    if not ident.session_id:
        return False, "missing_session_id", ident
    if not ident.role:
        return False, "unknown_user", ident
    policy = load_policy()
    grants = set(policy.get("roles", {}).get(ident.role, []))
    spec = (policy.get("tools") or {}).get(tool) or {}
    required = (spec.get("operations") or {}).get(operation)
    if not required:
        return False, "operation_not_defined", ident
    if required not in grants:
        return False, "role_not_authorized", ident
    return True, "ok", ident


def operation_allowed(system: str, operation: str, write: bool) -> bool:
    spec = system_policy(system)
    key = "write_ops" if write else "read_ops"
    return operation in (spec.get(key) or [])


def system_role_allowed(system: str, role: str, write: bool) -> bool:
    """Per-system least privilege; an unlisted role is denied when roles are declared."""
    spec = system_policy(system)
    roles = spec.get("write_roles" if write else "read_roles") or []
    if not roles:
        return True
    return role in roles


def resource_allowed(system: str, resource: str) -> bool:
    prefixes = system_policy(system).get("resource_prefixes") or []
    if not prefixes:
        return True
    return any(str(resource).startswith(p) for p in prefixes)


def max_params_bytes(system: str) -> int:
    return int(system_policy(system).get("max_params_bytes") or 65536)
