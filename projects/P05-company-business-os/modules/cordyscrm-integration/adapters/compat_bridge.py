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
        # Keep None when the source omitted the optional name: never invent text.
        items.append({"id": c.id, "name": c.name})
    return {"_fixture_marker": SYNTHETIC_MARKER,
            "items": items, "total": page.total}


def bridge_mapping(base_mapping: dict) -> dict:
    """Return a copy of the synthetic mapping with CRM fields = actual schema fields."""
    cfg = copy.deepcopy(base_mapping)
    if cfg.get("_fixture_marker") != SYNTHETIC_MARKER:
        raise ValueError("base mapping must be a marked synthetic fixture")
    cfg["crm_fields"] = {
        "customer_id": "id",       # actual CustomerListResponse.id
        "customer_name": "name",   # actual CustomerListResponse.name (optional)
    }
    cfg["bridge_note"] = "CRM fields id/name from recovered OpenAPI; OTOBO remains synthetic/UNVERIFIED"
    return cfg


def build_report_from_crm(adapter: CordysCRMAdapter, otobo_payload: dict, mapping: dict,
                          crosswalk: dict, compat_module: Any, original_engine: Any,
                          as_of, page_size: int = 20, max_pages: int = MAX_LIST_PAGES):
    """Read all customers through the adapter, then build the maintenance report."""
    page = adapter.list_all_customers(page_size=page_size, max_pages=max_pages)
    return build_report_from_adapter(page, otobo_payload, mapping, crosswalk,
                                     compat_module, original_engine, as_of)


def build_report_from_adapter(page: CustomerPage, otobo_payload: dict, mapping: dict,
                              crosswalk: dict, compat_module: Any, original_engine: Any,
                              as_of):
    """Run the existing compat.build_synthetic_report without changing it."""
    crm_payload = crm_page_to_compat_payload(page)
    cfg = bridge_mapping(mapping)
    # Delegate all business rules to the existing compat layer.
    return compat_module.build_synthetic_report(
        crm_payload, copy.deepcopy(otobo_payload), cfg,
        copy.deepcopy(crosswalk), original_engine, as_of)
