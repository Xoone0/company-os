"""Wiki.js GraphQL adapter: page read/search plus create/update mutations.

Only the approved path prefix from policy may be touched; update resolves the
page id by path first so callers cannot address arbitrary numeric ids.
"""
from __future__ import annotations

import json

from ..http_client import BackendError, request
from .. import systems
from .base import Adapter, ParamError, require_str, require_text

_GET = (
    "query($path:String!,$locale:String!){pages{singleByPath(path:$path,locale:$locale)"
    "{id path title description content contentType isPublished updatedAt}}}"
)
_LIST = (
    "query($limit:Int!){pages{list(limit:$limit){id path title description updatedAt}}}"
)
_CREATE = (
    "mutation($path:String!,$title:String!,$content:String!,$description:String!,$locale:String!){"
    "pages{create(path:$path,title:$title,content:$content,description:$description,"
    "editor:\"markdown\",isPublished:true,isPrivate:false,locale:$locale,tags:[]){responseResult{succeeded errorCode message}"
    "page{id path title}}}}"
)
_UPDATE = (
    "mutation($id:Int!,$content:String!,$title:String!,$description:String!){"
    "pages{update(id:$id,title:$title,content:$content,description:$description,"
    "editor:\"markdown\",isPublished:true,isPrivate:false,tags:[]){responseResult{succeeded errorCode message}page{id path title}}}}"
)


class WikiAdapter(Adapter):
    name = "wikijs"

    def _token(self) -> str:
        token = systems.secret(self.cfg, "token_env")
        if not token:
            raise BackendError("missing_credentials")
        return token

    def _graphql(self, query: str, variables: dict) -> dict:
        url = str(self.cfg.get("graphql_url") or "")
        body = json.dumps({"query": query, "variables": variables}, ensure_ascii=False).encode("utf-8")
        resp = request("POST", url, headers={"Content-Type": "application/json",
                                             "Authorization": "Bearer " + self._token()},
                       body=body, timeout=float(self.cfg.get("timeout_seconds", 10)))
        data = resp.json()
        if data.get("errors"):
            raise BackendError("wiki_graphql_error", resp.status)
        return data.get("data") or {}

    def _mutation_result(self, data: dict) -> dict:
        node = (((data.get("pages") or {}).get("create")) or ((data.get("pages") or {}).get("update")) or {})
        result = node.get("responseResult") or {}
        if not result.get("succeeded"):
            raise BackendError("wiki_rejected:" + str(result.get("errorCode") or "unknown"))
        page = node.get("page") or {}
        return {"id": page.get("id"), "path": page.get("path"), "title": page.get("title")}

    def read(self, operation: str, params: dict) -> dict:
        locale = str(self.cfg.get("locale") or "zh")
        if operation == "page.get":
            path = require_str(params, "path", max_len=512)
            self._log(operation, path)
            data = self._graphql(_GET, {"path": path, "locale": locale})
            page = ((data.get("pages") or {}).get("singleByPath"))
            if not page:
                raise BackendError("page_not_found")
            return {"page": page}
        if operation == "page.search":
            term = require_str(params, "term", max_len=128, allow_empty=True).lower()
            limit = max(1, min(int(params.get("limit", 25)), 50))
            self._log(operation, "pages.list")
            data = self._graphql(_LIST, {"limit": limit})
            items = ((data.get("pages") or {}).get("list")) or []
            if term:
                items = [p for p in items if term in str(p.get("path", "")).lower()
                         or term in str(p.get("title", "")).lower()]
            return {"items": items, "count": len(items)}
        raise BackendError("unsupported_operation")

    def write(self, operation: str, params: dict) -> dict:
        locale = str(self.cfg.get("locale") or "zh")
        if operation == "page.create":
            path = require_str(params, "path", max_len=512)
            title = require_str(params, "title", max_len=200)
            content = require_text(params, "content", max_len=200_000, allow_empty=True)
            description = require_str(params, "description", max_len=500, allow_empty=True)
            self._log(operation, path)
            data = self._graphql(_CREATE, {"path": path, "title": title, "content": content,
                                           "description": description, "locale": locale})
            return self._mutation_result(data)
        if operation == "page.update":
            path = require_str(params, "path", max_len=512)
            content = require_text(params, "content", max_len=200_000, allow_empty=True)
            self._log(operation, path + " (resolve)")
            found = ((self._graphql(_GET, {"path": path, "locale": locale}).get("pages") or {})
                     .get("singleByPath"))
            if not found:
                raise BackendError("page_not_found")
            title = str(params.get("title") or found.get("title") or "")
            description = str(params.get("description") or found.get("description") or "")
            data = self._graphql(_UPDATE, {"id": int(found["id"]), "content": content,
                                           "title": title, "description": description})
            out = self._mutation_result(data)
            out["previous_updated_at"] = found.get("updatedAt")
            return out
        raise BackendError("unsupported_operation")
