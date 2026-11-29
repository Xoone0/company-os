"""CordysCRM adapter.

CordysCRM (fit2cloud, GPLv3) exposes REST endpoints relative to the product
root (no `/api` prefix), authenticated with a per-user API Key pair sent as
`X-Access-Key` and `X-Secret-Key`. Documented routes used here:
  POST /account/page          customer list
  GET  /account/get           customer detail
  POST /account/contact/page  contacts of a customer
  POST /account/add           create customer
  POST /account/update        update customer
Paths are configurable because deployments differ by version/module set.
"""
from __future__ import annotations

import json
import urllib.parse

from ..http_client import BackendError, request
from .. import systems
from .base import Adapter, ParamError, require_dict, require_str

_DEFAULT_PATHS = {
    "customer.list": {"method": "POST", "path": "/account/page"},
    "customer.get": {"method": "GET", "path": "/account/get"},
    "contact.list": {"method": "POST", "path": "/account/contact/page"},
    "customer.create": {"method": "POST", "path": "/account/add"},
    "customer.update": {"method": "POST", "path": "/account/update"},
    "lead.list": {"method": "POST", "path": "/lead/page"},
    "opportunity.list": {"method": "POST", "path": "/opportunity/page"},
    "follow.list": {"method": "POST", "path": "/follow/record/page"},
    "product.list": {"method": "POST", "path": "/field/source/product"},
    "form.lead": {"method": "GET", "path": "/lead/module/form"},
    "form.opportunity": {"method": "GET", "path": "/opportunity/module/form"},
    "form.customer": {"method": "GET", "path": "/account/module/form"},
    "form.contact": {"method": "GET", "path": "/account/contact/module/form"},
    "form.follow": {"method": "GET", "path": "/follow/record/module/form"},
    "lead.create": {"method": "POST", "path": "/lead/add"},
    "opportunity.create": {"method": "POST", "path": "/opportunity/add"},
    "contact.create": {"method": "POST", "path": "/account/contact/add"},
    "follow.create": {"method": "POST", "path": "/follow/record/add"},
    "lead.get": {"method": "GET", "path": "/lead/get/{id}"},
    "opportunity.get": {"method": "GET", "path": "/opportunity/get/{id}"},
    "contact.get": {"method": "GET", "path": "/account/contact/get/{id}"},
    "lead.update": {"method": "POST", "path": "/lead/update"},
    "opportunity.update": {"method": "POST", "path": "/opportunity/update"},
    "contact.update": {"method": "POST", "path": "/account/contact/update"},
    "lead.transform": {"method": "POST", "path": "/lead/transform"},
}

_LIST_OPS = ("customer.list", "contact.list", "lead.list", "opportunity.list",
             "follow.list", "product.list")
_FORM_MODULES = ("lead", "opportunity", "customer", "contact", "follow")
# operation -> (params key, fields the record must carry). Values come from the
# caller; the adapter never fills in a business value.
_CREATE_OPS = {
    "lead.create": ("lead", ("name", "owner")),
    "opportunity.create": ("opportunity", ("name", "customerId", "contactId", "owner",
                                           "amount", "expectedEndTime")),
    "contact.create": ("contact", ("customerId", "name", "owner")),
    "follow.create": ("follow", ("content", "followMethod", "owner", "type")),
}
_NEEDS_PRODUCTS = ("lead.create", "opportunity.create")
_GET_OPS = {"lead.get": "lead", "opportunity.get": "opportunity", "contact.get": "contact"}
# Cordys updates replace the record, so an update reads it first and overlays the
# changes. Sending only the changed fields could blank the rest.
_UPDATE_OPS = {
    "lead.update": ("lead", "lead.get", ("name", "owner", "contact", "phone", "products")),
    "opportunity.update": ("opportunity", "opportunity.get",
                           ("name", "customerId", "amount", "products", "possible", "contactId",
                            "owner", "expectedEndTime", "follower", "followTime")),
    "contact.update": ("contact", "contact.get", ("customerId", "name", "phone", "owner")),
}


class CordysAdapter(Adapter):
    name = "cordys"

    def _headers(self) -> dict:
        access = systems.secret(self.cfg, "access_key_env")
        secret = systems.secret(self.cfg, "secret_key_env")
        if not access or not secret:
            raise BackendError("missing_credentials")
        return {"X-Access-Key": access, "X-Secret-Key": secret,
                "Content-Type": "application/json", "Accept": "application/json"}

    def _route(self, operation: str) -> dict:
        route = (self.cfg.get("paths") or {}).get(operation) or _DEFAULT_PATHS[operation]
        if isinstance(route, str):
            return {"method": "POST", "path": route}
        return {"method": str(route.get("method") or "POST").upper(),
                "path": str(route.get("path") or _DEFAULT_PATHS[operation]["path"])}

    def _url(self, operation: str) -> str:
        base = str(self.cfg.get("base_url") or "").rstrip("/")
        prefix = str(self.cfg.get("prefix") or "")
        if prefix and not base.endswith(prefix.rstrip("/")):
            base += prefix
        return base + self._route(operation)["path"]

    def _call(self, operation: str, payload: dict | None = None, query: dict | None = None) -> dict:
        route = self._route(operation)
        url = self._url(operation)
        query = dict(query or {})
        if "{id}" in url and "id" in query:
            url = url.replace("{id}", urllib.parse.quote(str(query.pop("id"))))
        if query:
            url += "?" + urllib.parse.urlencode({str(k): str(v) for k, v in query.items()})
        body = None
        if route["method"] != "GET":
            body = json.dumps(payload or {}, ensure_ascii=False).encode("utf-8")
        self._log(operation, route["method"] + " " + self._route(operation)["path"])
        resp = request(route["method"], url, headers=self._headers(), body=body,
                       timeout=float(self.cfg.get("timeout_seconds", 10)))
        data = resp.json()
        if data.get("success") is False:
            raise BackendError("backend_rejected", resp.status)
        code = data.get("code")
        # CordysCRM returns 100200 on success (0/200/1000 kept for other builds).
        if isinstance(code, int) and code not in (0, 200, 1000, 100200):
            raise BackendError("backend_error_code", resp.status)
        return data

    @staticmethod
    def _items(data: dict) -> list:
        payload = data.get("data")
        if isinstance(payload, list):
            return payload
        if isinstance(payload, dict):
            for key in ("list", "records", "rows", "items"):
                if isinstance(payload.get(key), list):
                    return payload[key]
        for key in ("list", "records", "rows"):
            if isinstance(data.get(key), list):
                return data[key]
        return []

    @staticmethod
    def _total(data: dict):
        payload = data.get("data")
        if isinstance(payload, dict) and payload.get("total") is not None:
            return payload["total"]
        return data.get("total")

    def _record(self, operation: str, record_id: str) -> dict:
        if "/" in record_id or "\\" in record_id or ".." in record_id:
            raise ParamError("invalid_id")
        payload = self._call(operation, None, {"id": record_id}).get("data")
        if not isinstance(payload, dict):
            raise BackendError("record_not_found")
        return payload

    def read(self, operation: str, params: dict) -> dict:
        if operation in _LIST_OPS:
            query = params.get("query") or {}
            if not isinstance(query, dict):
                raise ParamError("invalid_query")
            page = {"current": max(1, int(params.get("page", 1))),
                    "pageSize": max(1, min(int(params.get("page_size", 20)), 100))}
            body = {**page, **query}
            if operation == "contact.list" and params.get("customer_id"):
                body["accountId"] = require_str(params, "customer_id", max_len=64)
            data = self._call(operation, body)
            return {"items": self._items(data), "total": self._total(data)}
        if operation == "customer.get":
            record_id = require_str(params, "id", max_len=64)
            if "/" in record_id or "\\" in record_id or ".." in record_id:
                raise ParamError("invalid_id")
            data = self._call(operation, None, {"id": record_id})
            payload = data.get("data")
            return {"customer": payload if isinstance(payload, dict) else data}
        if operation in _GET_OPS:
            record_id = require_str(params, "id", max_len=64)
            return {_GET_OPS[operation]: self._record(operation, record_id)}
        if operation == "form.get":
            module = require_str(params, "module", max_len=32)
            if module not in _FORM_MODULES:
                raise ParamError("invalid_module")
            payload = self._call("form." + module).get("data")
            fields = payload.get("fields") if isinstance(payload, dict) else None
            return {"module": module, "fields": [
                {"id": f.get("id"), "name": f.get("name"), "type": f.get("type"),
                 "businessKey": f.get("businessKey"), "options": f.get("options") or [],
                 "rules": [r.get("key") for r in (f.get("rules") or [])]}
                for f in (fields or []) if f.get("type") != "DIVIDER"]}
        raise BackendError("unsupported_operation")

    def write(self, operation: str, params: dict) -> dict:
        if operation == "customer.create":
            payload = require_dict(params, "customer")
            if not payload.get("name"):
                raise ParamError("customer_name_required")
            data = self._call(operation, payload)
            record = data.get("data") if isinstance(data.get("data"), dict) else data
            return {"id": str(record.get("id") or record.get("accountId") or "")}
        if operation == "customer.update":
            payload = require_dict(params, "customer")
            record_id = require_str(params, "id", max_len=64)
            if not payload:
                raise ParamError("empty_update")
            data = self._call(operation, {**payload, "id": record_id})
            return {"updated": True, "id": record_id,
                    "data": data.get("data") if isinstance(data.get("data"), dict) else None}
        if operation in _UPDATE_OPS:
            key, get_op, fields = _UPDATE_OPS[operation]
            record_id = require_str(params, "id", max_len=64)
            changes = dict(require_dict(params, key))
            if not changes:
                raise ParamError("empty_update")
            new_fields = changes.pop("moduleFields", [])
            if not isinstance(new_fields, list):
                raise ParamError("invalid_moduleFields")
            unknown = [name for name in changes if name not in fields]
            if unknown:
                raise ParamError("unknown_field_" + str(unknown[0])[:32])
            current = self._record(get_op, record_id)
            body = {"id": record_id}
            for name in fields:
                if current.get(name) is not None:
                    body[name] = current[name]
            body.update(changes)
            merged = {m.get("fieldId"): m for m in (current.get("moduleFields") or [])
                      if isinstance(m, dict)}
            for item in new_fields:
                if not isinstance(item, dict) or not item.get("fieldId"):
                    raise ParamError("invalid_moduleFields")
                merged[item["fieldId"]] = item
            body["moduleFields"] = list(merged.values())
            if "products" in fields:
                body.setdefault("products", [])
            self._call(operation, body)
            return {"updated": True, "id": record_id}
        if operation == "lead.transform":
            record_id = require_str(params, "id", max_len=64)
            create = params.get("create_opportunity", False)
            if not isinstance(create, bool):
                raise ParamError("invalid_create_opportunity")
            body = {"clueId": record_id, "oppCreated": create}
            if create:
                body["oppName"] = require_str(params, "opportunity_name", max_len=200)
            data = self._call(operation, body)
            return {"transformed": True, "id": record_id, "result": data.get("data")}
        spec = _CREATE_OPS.get(operation)
        if spec:
            key, required = spec
            payload = dict(require_dict(params, key))
            for field in required:
                if payload.get(field) in (None, ""):
                    raise ParamError("missing_" + field)
            if operation in _NEEDS_PRODUCTS:
                products = payload.setdefault("products", [])
                if not isinstance(products, list):
                    raise ParamError("invalid_products")
            data = self._call(operation, payload)
            record = data.get("data")
            if isinstance(record, dict):
                return {"id": str(record.get("id") or "")}
            return {"id": str(record or "")}
        raise BackendError("unsupported_operation")
