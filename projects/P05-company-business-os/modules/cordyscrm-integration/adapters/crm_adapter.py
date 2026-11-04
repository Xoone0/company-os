"""Minimal CordysCRM adapter backed by the recovered OpenAPI contract.

Contract source: evidence/crm_openapi_20261028.json
  openapi 3.1.0, title cordys-crm, version 1.0.0
  POST /account/page -> CustomerPageRequest /
       PagerWithOptionListCustomerListResponse
  GET  /account/get/{id} -> CustomerGetResponse

The adapter does not authenticate and does not perform network requests by
default. Auth header names are declared because the schema requires them; no
values are embedded.
"""
from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import quote
from typing import Any

from .transport import OfflineTransport, Response, Transport


class ContractDriftError(ValueError):
    """Response/request shape does not match the recovered contract."""


class FieldNotVerifiedError(ValueError):
    """A required business mapping is not supported by verified evidence."""


LIST_PATH = "/account/page"
DETAIL_PATH = "/account/get/{id}"
AUTH_HEADER_NAMES = ("CSRF-TOKEN", "X-AUTH-TOKEN")


@dataclass(frozen=True)
class CustomerSummary:
    id: str
    name: str | None = None


@dataclass(frozen=True)
class CustomerPage:
    items: list[CustomerSummary]
    total: int
    current: int | None = None
    page_size: int | None = None


@dataclass(frozen=True)
class CustomerDetail:
    id: str
    name: str | None = None


class CordysCRMAdapter:
    """Contract-guarded adapter; transport is injectable and offline by default."""

    def __init__(self, transport: Transport | None = None):
        self.transport = transport or OfflineTransport()

    def list_request(self, current: int = 1, page_size: int = 20,
                     keyword: str | None = None) -> dict:
        if current < 1 or page_size < 1:
            raise ContractDriftError("current/pageSize must be positive")
        body: dict[str, Any] = {"current": current, "pageSize": page_size}
        if keyword:
            body["keyword"] = keyword
        return {"method": "POST", "path": LIST_PATH, "json": body,
                "header_names": list(AUTH_HEADER_NAMES)}

    def detail_request(self, customer_id: str) -> dict:
        if not isinstance(customer_id, str) or not customer_id.strip():
            raise ContractDriftError("customer_id must be a non-empty string")
        path = DETAIL_PATH.format(id=quote(customer_id.strip(), safe=""))
        return {"method": "GET", "path": path, "json": None,
                "header_names": list(AUTH_HEADER_NAMES)}

    def normalize_list_response(self, payload: Any) -> CustomerPage:
        if not isinstance(payload, dict):
            raise ContractDriftError("list response must be an object")
        if "items" in payload:
            raise ContractDriftError(
                "historical 'items' alias is not accepted; recovered schema uses 'list'")
        raw = payload.get("list")
        if not isinstance(raw, list):
            raise ContractDriftError("list response requires a 'list' array")
        total = payload.get("total")
        if type(total) is not int or total < len(raw):
            raise ContractDriftError("list response requires integer total >= list length")
        items: list[CustomerSummary] = []
        seen: set[str] = set()
        for idx, row in enumerate(raw):
            if not isinstance(row, dict):
                raise ContractDriftError(f"list row {idx} must be an object")
            cid = row.get("id")
            if not isinstance(cid, str) or not cid.strip():
                raise ContractDriftError(f"list row {idx} requires non-empty string id")
            cid = cid.strip()
            if cid in seen:
                raise ContractDriftError(f"duplicate customer id {cid!r}")
            seen.add(cid)
            name = row.get("name")
            if name is not None and not isinstance(name, str):
                raise ContractDriftError(f"list row {idx} name must be string or null")
            items.append(CustomerSummary(id=cid, name=name))
        current = payload.get("current")
        page_size = payload.get("pageSize")
        if current is not None and type(current) is not int:
            raise ContractDriftError("current must be integer when present")
        if page_size is not None and type(page_size) is not int:
            raise ContractDriftError("pageSize must be integer when present")
        return CustomerPage(items=items, total=total, current=current, page_size=page_size)

    def normalize_detail_response(self, payload: Any) -> CustomerDetail:
        if not isinstance(payload, dict):
            raise ContractDriftError("detail response must be an object")
        cid = payload.get("id")
        if not isinstance(cid, str) or not cid.strip():
            raise ContractDriftError("detail response requires non-empty string id (required by schema)")
        name = payload.get("name")
        if name is not None and not isinstance(name, str):
            raise ContractDriftError("detail name must be string or null")
        return CustomerDetail(id=cid.strip(), name=name)

    def list_customers(self, current: int = 1, page_size: int = 20,
                       keyword: str | None = None) -> CustomerPage:
        req = self.list_request(current, page_size, keyword)
        resp: Response = self.transport.request(
            req["method"], req["path"], json_body=req["json"],
            headers={name: "<not-provided>" for name in req["header_names"]})
        if resp.status != 200:
            raise ContractDriftError(f"CRM list HTTP status {resp.status}")
        return self.normalize_list_response(resp.body)
