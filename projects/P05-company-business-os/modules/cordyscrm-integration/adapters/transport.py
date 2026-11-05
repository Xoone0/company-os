"""Offline-only transports for recovery adapters.

No sockets, requests, or network libraries are imported here.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


class TransportError(RuntimeError):
    """Transport failed; callers must fail closed."""


class OfflineNetworkDisabled(TransportError):
    """Raised when a caller attempts a real network request."""


@dataclass(frozen=True)
class Response:
    status: int
    body: Any
    headers: dict[str, str] = field(default_factory=dict)


class Transport(Protocol):
    def request(self, method: str, path: str, *, json_body: Any = None,
                headers: dict[str, str] | None = None) -> Response:
        ...


class OfflineTransport:
    """Default transport: refuse every network operation."""

    def request(self, method: str, path: str, *, json_body: Any = None,
                headers: dict[str, str] | None = None) -> Response:
        raise OfflineNetworkDisabled("offline transport: real network is disabled")


class MockTransport:
    """Deterministic in-memory transport for synthetic tests only."""

    def __init__(self, routes: dict[tuple[str, str], Any]):
        self.routes = dict(routes)
        self.calls: list[dict] = []

    def request(self, method: str, path: str, *, json_body: Any = None,
                headers: dict[str, str] | None = None) -> Response:
        key = (method.upper(), path)
        if key not in self.routes:
            raise TransportError(f"no mock route for {method.upper()} {path}")
        self.calls.append({"method": method.upper(), "path": path,
                           "json": json_body, "header_names": sorted((headers or {}).keys())})
        value = self.routes[key]
        if callable(value):
            value = value(json_body)
        if isinstance(value, Response):
            return value
        return Response(status=200, body=value)


OFFLINE_TRANSPORTS = (OfflineTransport, MockTransport)


def is_offline_transport(transport: Any) -> bool:
    """Exact types only: a subclass or a self-declared transport is not trusted."""
    return type(transport) in OFFLINE_TRANSPORTS
