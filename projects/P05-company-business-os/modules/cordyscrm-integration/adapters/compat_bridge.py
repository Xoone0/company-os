# -*- coding: utf-8 -*-
"""Bridge between the recovered CRM adapter and the existing offline compat layer.

The bridge does not modify compat.py, the maintenance engine, or fixtures. It
only translates a schema-shaped CustomerPage into the synthetic payload shape
that the existing compat layer already consumes, and supplies a bridge-only
mapping config whose CRM fields are the actual OpenAPI fields id/name.
"""
from __future__ import annotations

import copy
from typing import Any

from .crm_adapter import (MAX_LIST_PAGES, SOURCE_OFFLINE_TRANSPORT, SOURCE_SYNTHETIC_FIXTURE,
                          SYNTHETIC_MARKER, CordysCRMAdapter, CustomerPage,
                          IncompleteCustomerListError)

SYNTHETIC_SOURCES = frozenset({SOURCE_SYNTHETIC_FIXTURE, SOURCE_OFFLINE_TRANSPORT})
C_TICKET_001_FIELD_PAIRS = (
    ("ticket_id", "ticket_id"),
    ("otobo_customer_ref", "customer_ref"),
    ("state", "state"),
    ("priority", "priority"),
    ("followup_on", "followup_on"),
    ("updated_at", "updated_at"),
)


class NonSyntheticSourceError(ValueError):
    """The input is not known to come from a synthetic fixture or offline transport."""


def crm_page_to_compat_payload(page: CustomerPage) -> dict:
    """Build a synthetic compat input from a complete page of known synthetic source."""
    if not isinstance(page, CustomerPage):
        raise TypeError("bridge requires a normalized CustomerPage from the CRM adapter")
    if page.source not in SYNTHETIC_SOURCES:
        raise NonSyntheticSourceError(f"bridge refuses customer data from source {page.source!r}")
    if len(page.items) != page.total:
        raise IncompleteCustomerListError(
            f"bridge requires all customers: got {len(page.items)} of {page.total}")
    items = []
    for c in page.items:
        if c.name is not None and not isinstance(c.name, str):
            raise TypeError("CustomerSummary.name must be str or None")
        clean_name = c.name if (isinstance(c.name, str) and c.name.strip()) else None
        # Keep None when the source omitted or blanked the optional name: never invent text.
        items.append({"id": c.id, "name": clean_name})
    return {"_fixture_marker": SYNTHETIC_MARKER,
            "items": items, "total": page.total}


def otobo_tickets_to_compat_payload(tickets: Any, base_mapping: dict) -> dict:
    """Translate normalized C-TICKET-001 Ticket objects into the synthetic compat payload."""
    if not isinstance(base_mapping, dict) or base_mapping.get("_fixture_marker") != SYNTHETIC_MARKER:
        raise ValueError("base mapping must be a marked synthetic fixture")
    otobo_fields = base_mapping.get("otobo_fields")
    if not isinstance(otobo_fields, dict) or not all(
        isinstance(otobo_fields.get(k), str) and bool(otobo_fields[k].strip())
        for k, _ in C_TICKET_001_FIELD_PAIRS
    ):
        raise ValueError("base mapping requires complete otobo_fields for C-TICKET-001")
    if not isinstance(tickets, (list, tuple)):
        raise TypeError("bridge requires a list or tuple of normalized C-TICKET-001 Ticket objects")
    records = []
    for idx, t in enumerate(tickets):
        if not all(hasattr(t, attr) for _, attr in C_TICKET_001_FIELD_PAIRS):
            raise TypeError(f"ticket row {idx} must be a normalized C-TICKET-001 Ticket object")
        records.append({otobo_fields[cfg_key]: getattr(t, attr)
                        for cfg_key, attr in C_TICKET_001_FIELD_PAIRS})
    return {"_fixture_marker": SYNTHETIC_MARKER, "demo_ticket_records": records}


def bridge_mapping(base_mapping: dict) -> dict:
    """Return a copy of the synthetic mapping with CRM fields = actual schema fields."""
    if not isinstance(base_mapping, dict) or base_mapping.get("_fixture_marker") != SYNTHETIC_MARKER:
        raise ValueError("base mapping must be a marked synthetic fixture")
    cfg = copy.deepcopy(base_mapping)
    cfg["crm_fields"] = {
        "customer_id": "id",       # actual CustomerListResponse.id
        "customer_name": "name",   # actual CustomerListResponse.name (optional)
    }
    cfg["bridge_note"] = "CRM fields id/name from recovered OpenAPI; OTOBO remains synthetic/UNVERIFIED"
    return cfg


def build_report_from_crm(adapter: CordysCRMAdapter, otobo_payload: dict | list | tuple, mapping: dict,
                          crosswalk: dict, compat_module: Any, original_engine: Any,
                          as_of, page_size: int = 20, max_pages: int = MAX_LIST_PAGES):
    """Read all customers through the adapter, then build the maintenance report."""
    page = adapter.list_all_customers(page_size=page_size, max_pages=max_pages)
    return build_report_from_adapter(page, otobo_payload, mapping, crosswalk,
                                     compat_module, original_engine, as_of)


def build_report_from_adapter(page: CustomerPage, otobo_payload: dict | list | tuple, mapping: dict,
                              crosswalk: dict, compat_module: Any, original_engine: Any,
                              as_of):
    """Run the existing compat.build_synthetic_report without changing it."""
    crm_payload = crm_page_to_compat_payload(page)
    cfg = bridge_mapping(mapping)
    otobo_doc = (otobo_tickets_to_compat_payload(otobo_payload, cfg)
                 if isinstance(otobo_payload, (list, tuple))
                 else copy.deepcopy(otobo_payload))
    # Delegate all business rules to the existing compat layer.
    return compat_module.build_synthetic_report(
        crm_payload, otobo_doc, cfg,
        copy.deepcopy(crosswalk), original_engine, as_of)
