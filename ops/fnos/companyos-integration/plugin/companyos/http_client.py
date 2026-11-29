"""Small HTTP client with a hard size cap and same-origin redirect policy.

No third-party dependency; headers are never echoed in errors so bearer/basic
credentials cannot leak through an exception string.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

MAX_BODY = 1_500_000


class BackendError(Exception):
    def __init__(self, code: str, status: int = 0):
        super().__init__(code)
        self.code = code
        self.status = status


@dataclass
class Response:
    status: int
    body: bytes
    content_type: str

    def json(self):
        try:
            return json.loads(self.body.decode("utf-8") or "{}")
        except Exception:
            raise BackendError("backend_invalid_json", self.status)


class _SameOriginRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, origin: str):
        self.origin = origin

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urllib.parse.urlsplit(newurl)
        origin = urllib.parse.urlsplit(self.origin)
        if (target.scheme, target.netloc) != (origin.scheme, origin.netloc):
            raise BackendError("cross_origin_redirect_blocked", code)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def request(method: str, url: str, *, headers: dict | None = None,
            body: bytes | None = None, timeout: float = 10.0) -> Response:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise BackendError("invalid_endpoint")
    opener = urllib.request.build_opener(_SameOriginRedirect(url))
    req = urllib.request.Request(url, data=body, headers=headers or {}, method=method.upper())
    try:
        with opener.open(req, timeout=float(timeout)) as resp:
            data = resp.read(MAX_BODY + 1)
            if len(data) > MAX_BODY:
                raise BackendError("backend_response_too_large", resp.status)
            return Response(resp.status, data, resp.headers.get("Content-Type", ""))
    except urllib.error.HTTPError as exc:
        raise BackendError("backend_http_%d" % exc.code, exc.code)
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", "")
        raise BackendError("backend_unreachable" if "timed out" not in str(reason) else "backend_timeout")
    except TimeoutError:
        raise BackendError("backend_timeout")
