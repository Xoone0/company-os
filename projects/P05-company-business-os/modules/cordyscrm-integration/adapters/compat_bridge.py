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

from .crm_adapter import CustomerPage

SYNTHETIC_MARKER = "COMPANY_OS_SYNTHETIC_ONLY_V0"


def crm_page_to_compat_payload(page: CustomerPage) -> dict:
    """Build a synthetic compat input from a schema-shaped CustomerPage."""
    if not isinstance(page, CustomerPage):
        raise TypeError("bridge requires a normalized CustomerPage from the CRM adapter")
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
