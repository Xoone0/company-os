"""fnOS storage adapter over WebDAV with strict root confinement.

Only paths inside the configured root are addressable. Traversal, backslashes,
control characters and absolute escapes are rejected before any HTTP call.
"""
from __future__ import annotations

import base64
import posixpath
import urllib.parse
import xml.etree.ElementTree as ET

from ..http_client import BackendError, request
from .. import systems
from .base import Adapter, ParamError, require_str, require_text

_DAV = "{DAV:}"


class FnosAdapter(Adapter):
    name = "fnos"

    def _root(self) -> str:
        root = str(self.cfg.get("root") or "/")
        if not root.startswith("/"):
            root = "/" + root
        if not root.endswith("/"):
            root += "/"
        return root

    def _headers(self) -> dict:
        token = systems.secret(self.cfg, "token_env")
        if token:
            return {"Authorization": "Bearer " + token}
        user = systems.secret(self.cfg, "user_env")
        password = systems.secret(self.cfg, "password_env")
        if not user or not password:
            raise BackendError("missing_credentials")
        raw = base64.b64encode((user + ":" + password).encode("utf-8")).decode("ascii")
        return {"Authorization": "Basic " + raw}

    def _path(self, raw: str) -> str:
        if not raw.startswith("/"):
            raise ParamError("path_must_be_absolute")
        if "\\" in raw or ".." in raw.split("/") or "//" in raw:
            raise ParamError("path_not_allowed")
        if any(ord(ch) < 32 for ch in raw):
            raise ParamError("path_not_allowed")
        norm = posixpath.normpath(raw)
        if norm == "/" or not (norm + "/").startswith(self._root()):
            raise ParamError("path_outside_allowed_root")
        return norm

    def _url(self, path: str) -> str:
        base = str(self.cfg.get("webdav_url") or "").rstrip("/")
        quoted = "/".join(urllib.parse.quote(seg, safe="") for seg in path.strip("/").split("/"))
        return base + "/" + quoted

    def _call(self, method: str, path: str, *, body: bytes | None = None,
              headers: dict | None = None):
        merged = {**self._headers(), **(headers or {})}
        return request(method, self._url(path), headers=merged, body=body,
                       timeout=float(self.cfg.get("timeout_seconds", 15)))

    def read(self, operation: str, params: dict) -> dict:
        if operation == "file.get":
            path = self._path(require_str(params, "path", max_len=1024))
            self._log(operation, path)
            resp = self._call("GET", path)
            ctype = resp.content_type or ""
            if ctype.startswith("text/") or "json" in ctype or "xml" in ctype:
                text = resp.body.decode("utf-8", "replace")
                return {"path": path, "size": len(resp.body), "encoding": "utf-8", "content": text}
            return {"path": path, "size": len(resp.body), "encoding": "base64",
                    "content_base64": base64.b64encode(resp.body).decode("ascii")}
        if operation == "file.list":
            path = self._path(require_str(params, "path", max_len=1024))
            self._log(operation, path)
            body = (b'<?xml version="1.0" encoding="utf-8"?>'
                    b'<d:propfind xmlns:d="DAV:"><d:prop><d:displayname/><d:getcontentlength/>'
                    b'<d:getlastmodified/><d:resourcetype/></d:prop></d:propfind>')
            resp = self._call("PROPFIND", path, body=body, headers={"Depth": "1",
                                                                    "Content-Type": "application/xml"})
            return {"path": path, "items": self._parse_listing(resp.body, path)}
        raise BackendError("unsupported_operation")

    def _parse_listing(self, payload: bytes, base: str) -> list[dict]:
        try:
            root = ET.fromstring(payload)
        except Exception:
            raise BackendError("backend_invalid_xml")
        items = []
        for node in root.findall(".//" + _DAV + "response"):
            href = (node.findtext(_DAV + "href") or "").strip()
            if not href:
                continue
            rel = urllib.parse.unquote(urllib.parse.urlsplit(href).path)
            if rel.rstrip("/") == base.rstrip("/"):
                continue
            prop = node.find(_DAV + "propstat/" + _DAV + "prop")
            is_dir = prop is not None and prop.find(_DAV + "resourcetype/" + _DAV + "collection") is not None
            size = int(prop.findtext(_DAV + "getcontentlength") or 0) if prop is not None else 0
            items.append({"path": rel, "name": posixpath.basename(rel.rstrip("/")),
                          "is_dir": is_dir, "size": size,
                          "modified": prop.findtext(_DAV + "getlastmodified") if prop is not None else None})
        return sorted(items, key=lambda x: x["path"])

    def write(self, operation: str, params: dict) -> dict:
        if operation == "file.put":
            path = self._path(require_str(params, "path", max_len=1024))
            if "content_base64" in params:
                try:
                    body = base64.b64decode(str(params["content_base64"]), validate=True)
                except Exception:
                    raise ParamError("invalid_content_base64")
                ctype = "application/octet-stream"
            else:
                body = require_text(params, "content", max_len=1_000_000, allow_empty=True).encode("utf-8")
                ctype = str(params.get("content_type") or "text/plain; charset=utf-8")
            self._log(operation, path)
            resp = self._call("PUT", path, body=body, headers={"Content-Type": ctype})
            return {"path": path, "bytes": len(body), "status": resp.status,
                    "etag": ""}
        if operation == "file.mkdir":
            path = self._path(require_str(params, "path", max_len=1024))
            self._log(operation, path)
            resp = self._call("MKCOL", path)
            return {"path": path, "status": resp.status}
        if operation == "file.move":
            path = self._path(require_str(params, "path", max_len=1024))
            dest = self._path(require_str(params, "dest", max_len=1024))
            if path.rstrip("/") == dest.rstrip("/"):
                raise ParamError("same_source_and_destination")
            self._log(operation, path + " -> " + dest)
            resp = self._call("MOVE", path, headers={
                "Destination": self._url(dest),
                "Overwrite": "F" if params.get("overwrite") in (False, "F", "f", 0) else "T",
            })
            return {"from": path, "to": dest, "status": resp.status}
        raise BackendError("unsupported_operation")
