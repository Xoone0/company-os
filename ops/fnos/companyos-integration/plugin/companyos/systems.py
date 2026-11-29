"""Load system endpoints and resolve credentials from the environment."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

from .paths import config_file

_DEFAULT = config_file("systems.json")


def config_path() -> Path:
    return Path(os.environ.get("COMPANYOS_SYSTEMS", str(_DEFAULT)))


def load() -> dict:
    path = config_path()
    if not path.exists():
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def system(name: str) -> dict:
    return dict(load().get(name) or {})


def secret(cfg: dict, key: str, file_key: str = "") -> str:
    """Resolve a credential: env var first, then an optional 0600 token file.

    The value is only returned to the adapter; it never enters results or audit.
    """
    env_name = str(cfg.get(key) or "").strip()
    if env_name:
        value = os.environ.get(env_name, "").strip()
        if value:
            return value
    path_value = str(cfg.get(file_key or (key.replace("_env", "") + "_file")) or "").strip()
    if not path_value:
        return ""
    path = Path(path_value)
    try:
        if path.is_file():
            return path.read_text(encoding="utf-8").strip()
    except Exception:
        return ""
    return ""


def username(cfg: dict) -> str:
    """Non-secret login name: env var if set, else the `user` field in config."""
    value = secret(cfg, "user_env")
    return value or str(cfg.get("user") or "").strip()


def missing_reason(name: str) -> Optional[str]:
    """Return None when configured enough to attempt a call, else a stable code."""
    cfg = system(name)
    if not cfg:
        return "system_not_configured"
    if name == "otobo":
        if not cfg.get("base_url"):
            return "missing_base_url"
        if not username(cfg) or not secret(cfg, "password_env"):
            return "missing_credentials"
    elif name == "cordys":
        if not cfg.get("base_url"):
            return "missing_base_url"
        if not secret(cfg, "access_key_env") or not secret(cfg, "secret_key_env"):
            return "missing_credentials"
    elif name == "wikijs":
        if not cfg.get("graphql_url"):
            return "missing_graphql_url"
        if not secret(cfg, "token_env"):
            return "missing_credentials"
    elif name == "fnos":
        if not cfg.get("webdav_url"):
            return "missing_webdav_url"
        if not secret(cfg, "token_env") and not (
            username(cfg) and secret(cfg, "password_env")
        ):
            return "missing_credentials"
    return None


def summary() -> dict:
    out = {}
    for name in ("otobo", "cordys", "wikijs", "fnos"):
        reason = missing_reason(name)
        out[name] = {"configured": reason is None, "reason": reason or "ok"}
    return out
