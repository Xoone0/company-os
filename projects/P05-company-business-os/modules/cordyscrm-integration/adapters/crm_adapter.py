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

from dataclasses import dataclass, replace
from urllib.parse import quote
from typing import Any

from .transport import (
    TRANSIENT_HTTP_STATUSES,
    OfflineTransport,
    Response,
    TransientUpstreamError,
    Transport,
    is_offline_transport,
    is_readonly_transport,
)


class ContractDriftError(ValueError):
    """Response/request shape does not match the recovered contract."""


class IncompleteCustomerListError(ContractDriftError):
    """The full customer list could not be read as one consistent list."""


class FieldNotVerifiedError(ValueError):
    """A required business mapping is not supported by verified evidence."""


LIST_PATH = "/account/page"
DETAIL_PATH = "/account/get/{id}"
AUTH_HEADER_NAMES = ("CSRF-TOKEN", "X-AUTH-TOKEN")
MAX_LIST_PAGES = 500

SYNTHETIC_MARKER = "COMPANY_OS_SYNTHETIC_ONLY_V0"
SOURCE_SYNTHETIC_FIXTURE = "synthetic_fixture"
SOURCE_OFFLINE_TRANSPORT = "offline_transport"
SOURCE_READONLY_TRANSPORT = "readonly_transport"
SOURCE_UNVERIFIED = "unverified"


def _normalize_optional_name(name: Any, error_message: str) -> str | None:
    if name is None:
        return None
    if not isinstance(name, str):
        raise ContractDriftError(error_message)
    return name if name.strip() else None


def _raise_for_http_status(status: int, operation: str) -> None:
    if status in TRANSIENT_HTTP_STATUSES:
        raise TransientUpstreamError(status, f"{operation} transient HTTP status {status}")
    if status != 200:
        raise ContractDriftError(f"{operation} HTTP status {status}")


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
    source: str = SOURCE_UNVERIFIED


@dataclass(frozen=True)
class CustomerDetail:
    id: str
    name: str | None = None
    source: str = SOURCE_UNVERIFIED


class CordysCRMAdapter:
    """Contract-guarded adapter; transport is injectable and offline by default."""

    def __init__(self, transport: Transport | None = None):
        self.transport = transport or OfflineTransport()

    def _transport_source(self, body: Any) -> str:
        if is_readonly_transport(self.transport) and isinstance(body, dict) and "_fixture_marker" in body:
            raise ContractDriftError("readonly transport refuses synthetic-marked payload")
        if is_offline_transport(self.transport):
            return SOURCE_OFFLINE_TRANSPORT
        if is_readonly_transport(self.transport):
            return SOURCE_READONLY_TRANSPORT
        return SOURCE_UNVERIFIED

    def list_request(self, current: int = 1, page_size: int = 20,
                     keyword: str | None = None) -> dict:
        if type(current) is not int or type(page_size) is not int or current < 1 or page_size < 1:
            raise ContractDriftError("current/pageSize must be positive integers")
        body: dict[str, Any] = {"current": current, "pageSize": page_size}
        if keyword:
            body["keyword"] = keyword
        return {"method": "POST", "path": LIST_PATH, "json": body,
                "header_names": list(AUTH_HEADER_NAMES)}

    def detail_request(self, customer_id: str) -> dict:
        if not isinstance(customer_id, str) or not customer_id.strip():
            raise ContractDriftError("customer_id must be a non-empty string")
        cid = customer_id.strip()
        if cid in {".", ".."}:
            raise ContractDriftError("customer_id must not be a dot-segment")
        path = DETAIL_PATH.format(id=quote(cid, safe=""))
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
            name = _normalize_optional_name(
                row.get("name"), f"list row {idx} name must be string or null"
            )
            items.append(CustomerSummary(id=cid, name=name))
        current = payload.get("current")
        page_size = payload.get("pageSize")
        if current is not None and type(current) is not int:
            raise ContractDriftError("current must be integer when present")
        if page_size is not None and type(page_size) is not int:
            raise ContractDriftError("pageSize must be integer when present")
        source = (SOURCE_SYNTHETIC_FIXTURE if payload.get("_fixture_marker") == SYNTHETIC_MARKER
                  else SOURCE_UNVERIFIED)
        return CustomerPage(items=items, total=total, current=current, page_size=page_size,
                            source=source)

    def normalize_detail_response(self, payload: Any) -> CustomerDetail:
        if not isinstance(payload, dict):
            raise ContractDriftError("detail response must be an object")
        cid = payload.get("id")
        if not isinstance(cid, str) or not cid.strip():
            raise ContractDriftError("detail response requires non-empty string id (required by schema)")
        name = _normalize_optional_name(payload.get("name"), "detail name must be string or null")
        source = (SOURCE_SYNTHETIC_FIXTURE if payload.get("_fixture_marker") == SYNTHETIC_MARKER
                  else SOURCE_UNVERIFIED)
        return CustomerDetail(id=cid.strip(), name=name, source=source)

    def get_customer(self, customer_id: str) -> CustomerDetail:
        """Fetch and normalize a single customer detail record with fail-closed source & ID checks."""
        req = self.detail_request(customer_id)
        expected_id = customer_id.strip()
        resp: Response = self.transport.request(
            req["method"], req["path"], json_body=req["json"],
            headers={name: "<not-provided>" for name in req["header_names"]})
        _raise_for_http_status(resp.status, "CRM detail")
        source = self._transport_source(resp.body)
        detail = self.normalize_detail_response(resp.body)
        if detail.id != expected_id:
            raise ContractDriftError(
                f"detail response id {detail.id!r} does not match requested {expected_id!r}"
            )
        return replace(detail, source=source)

    def list_customers(self, current: int = 1, page_size: int = 20,
                       keyword: str | None = None) -> CustomerPage:
        req = self.list_request(current, page_size, keyword)
        resp: Response = self.transport.request(
            req["method"], req["path"], json_body=req["json"],
            headers={name: "<not-provided>" for name in req["header_names"]})
        _raise_for_http_status(resp.status, "CRM list")
        # The transport decides the source: a marker in a response body proves nothing.
        source = self._transport_source(resp.body)
        return replace(self.normalize_list_response(resp.body), source=source)

    def list_all_customers(self, page_size: int = 20, keyword: str | None = None,
                           max_pages: int = MAX_LIST_PAGES) -> CustomerPage:
        """Read every page until the row count equals total, or fail with no partial list."""
        if type(max_pages) is not int or max_pages < 1:
            raise ContractDriftError("max_pages must be a positive integer")
        items: list[CustomerSummary] = []
        seen: set[str] = set()
        total: int | None = None
        source = SOURCE_UNVERIFIED
        for current in range(1, max_pages + 1):
            page = self.list_customers(current, page_size, keyword)
            source = page.source
            if total is None:
                total = page.total
            elif page.total != total:
                raise IncompleteCustomerListError(
                    f"total changed from {total} to {page.total} on page {current}")
            if not page.items and len(items) < total:
                raise IncompleteCustomerListError(
                    f"empty page {current} after {len(items)} of {total} customers")
            for item in page.items:
                if item.id in seen:
                    raise IncompleteCustomerListError(
                        f"duplicate customer id {item.id!r} on page {current}")
                seen.add(item.id)
                items.append(item)
            if len(items) > total:
                raise IncompleteCustomerListError(
                    f"read {len(items)} customers but total is {total}")
            if len(items) == total:
                return CustomerPage(items=items, total=total, page_size=page_size, source=source)
        raise IncompleteCustomerListError(
            f"page limit {max_pages} reached after {len(items)} of {total} customers")
