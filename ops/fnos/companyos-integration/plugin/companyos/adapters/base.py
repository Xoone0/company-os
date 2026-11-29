"""Adapter base contract: strict parameter validation and normalized results."""
from __future__ import annotations

from typing import Any, Dict

from ..http_client import BackendError


class ParamError(ValueError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def require_str(params: Dict[str, Any], key: str, *, max_len: int = 512,
                allow_empty: bool = False) -> str:
    value = params.get(key)
    if not isinstance(value, str):
        raise ParamError("invalid_" + key)
    value = value.strip()
    if not value and not allow_empty:
        raise ParamError("missing_" + key)
    if len(value) > max_len:
        raise ParamError("too_long_" + key)
    if any(ord(ch) < 32 for ch in value):
        raise ParamError("control_char_" + key)
    return value


def require_dict(params: Dict[str, Any], key: str) -> Dict[str, Any]:
    value = params.get(key)
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ParamError("invalid_" + key)
    return value


def require_text(params: Dict[str, Any], key: str, *, max_len: int = 200_000,
                 allow_empty: bool = False) -> str:
    """Like require_str but preserves leading/trailing whitespace (page/file bodies)."""
    value = params.get(key)
    if not isinstance(value, str):
        raise ParamError("invalid_" + key)
    if not value and not allow_empty:
        raise ParamError("missing_" + key)
    if len(value) > max_len:
        raise ParamError("too_long_" + key)
    if any(ord(ch) < 32 and ch not in "\n\r\t" for ch in value):
        raise ParamError("control_char_" + key)
    return value


class Adapter:
    name = ""

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.calls: list[dict] = []

    def read(self, operation: str, params: dict) -> dict:
        raise BackendError("unsupported_operation")

    def write(self, operation: str, params: dict) -> dict:
        raise BackendError("unsupported_operation")

    def _log(self, operation: str, target: str) -> None:
        self.calls.append({"operation": operation, "target": target})
