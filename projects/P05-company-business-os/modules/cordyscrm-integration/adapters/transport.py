"""Offline-only transports for recovery adapters.

No sockets, requests, or network libraries are imported here.
"""
from __future__ import annotations

from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from typing import Any, Protocol

TRANSIENT_HTTP_STATUSES = frozenset({429, 502, 503})
READONLY_POST_PATHS = frozenset({"/account/page"})


class TransportError(RuntimeError):
    """Transport failed; callers must fail closed."""


class OfflineNetworkDisabled(TransportError):
    """Raised when a caller attempts a real network request."""


class TransientUpstreamError(TransportError):
    """HTTP 429/502/503 transient upstream unavailability (distinct from ContractDriftError)."""

    def __init__(self, status: int, message: str | None = None):
        if type(status) is not int:
            raise TypeError("HTTP status must be an int")
        self.status = status
        super().__init__(message or f"transient upstream HTTP status {status}")


class ReadonlyViolationError(TransportError):
    """Raised when a non-readonly HTTP operation is attempted through ReadonlyTransport."""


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


class ReadonlyTransport:
    """Explicit read-only transport wrapper enforcing GET or allowlisted query POST only."""

    def __init__(self, sender: Transport | Callable[..., Response], *,
                 allowed_post_paths: Collection[str] = READONLY_POST_PATHS):
        if isinstance(sender, (OfflineTransport, MockTransport)):
            raise TypeError("ReadonlyTransport cannot wrap OfflineTransport or MockTransport")
        if hasattr(sender, "request") and callable(sender.request):
            self._send = sender.request
        elif callable(sender):
            self._send = sender
        else:
            raise TypeError("ReadonlyTransport requires a Transport or callable sender")
        post_paths = tuple(allowed_post_paths)
        if not all(isinstance(p, str) and p.startswith("/") and not p.startswith("//") for p in post_paths):
            raise ValueError("allowed_post_paths must contain single-leading-'/' path strings")
        self.allowed_post_paths = frozenset(post_paths)
        self.calls: list[dict[str, Any]] = []

    def request(self, method: str, path: str, *, json_body: Any = None,
                headers: dict[str, str] | None = None) -> Response:
        if (
            not isinstance(method, str)
            or not isinstance(path, str)
            or not path.startswith("/")
            or path.startswith("//")
        ):
            raise ReadonlyViolationError("read-only transport requires valid method and single-leading-'/' path")
        upper = method.upper()
        is_allowed_get = upper == "GET" and json_body is None
        is_allowed_query_post = upper == "POST" and path in self.allowed_post_paths
        if not (is_allowed_get or is_allowed_query_post):
            raise ReadonlyViolationError(f"read-only transport refuses {upper} {path}")
        # Never record header values/tokens in call audit trail.
        self.calls.append({
            "method": upper,
            "path": path,
            "header_names": sorted((headers or {}).keys()),
        })
        resp = self._send(upper, path, json_body=json_body, headers=headers)
        if not isinstance(resp, Response) or type(resp.status) is not int:
            raise TransportError("read-only sender must return a Response with integer status")
        return resp


OFFLINE_TRANSPORTS = (OfflineTransport, MockTransport)


def is_offline_transport(transport: Any) -> bool:
    """Exact types only: a subclass or a self-declared transport is not trusted."""
    return type(transport) in OFFLINE_TRANSPORTS


def is_readonly_transport(transport: Any) -> bool:
    """Exact ReadonlyTransport type only: subclasses or self-declared transports are not trusted."""
    return type(transport) is ReadonlyTransport
