"""Trusted session identity for Company OS tools.

Roles are resolved from the gateway session user id against the policy file.
Nothing in a tool's arguments can assert identity or role.
"""
from __future__ import annotations

from dataclasses import dataclass

from gateway.session_context import get_session_env


@dataclass(frozen=True)
class Identity:
    user_id: str
    session_id: str
    session_key: str
    platform: str
    role: str


def current_identity() -> Identity:
    return Identity(
        user_id=get_session_env("HERMES_SESSION_USER_ID", "").strip(),
        session_id=get_session_env("HERMES_SESSION_ID", "").strip(),
        session_key=get_session_env("HERMES_SESSION_KEY", "").strip(),
        platform=get_session_env("HERMES_SESSION_PLATFORM", "").strip(),
        role="",  # filled by policy.resolve
    )
