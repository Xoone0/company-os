"""Field status registry for the recovery adapters.

Only fields directly supported by the recovered CordysCRM OpenAPI are marked
VERIFIED_SCHEMA. OTOBO real fields remain UNVERIFIED because no original
GenericInterface/response schema is available.
"""
from __future__ import annotations

from collections.abc import Mapping

CRM_FIELD_STATUS = {
    "id": "VERIFIED_SCHEMA",
    "name": "VERIFIED_SCHEMA",
    "current": "VERIFIED_SCHEMA",
    "pageSize": "VERIFIED_SCHEMA",
    "total": "VERIFIED_SCHEMA",
    "list": "VERIFIED_SCHEMA",
}

CRM_FIELD_REQUIREDNESS = {
    "id": {"list": False, "detail": True},
    "name": {"list": False, "detail": False},
}

OTOBO_FIELD_STATUS = {
    "ticket_id": "UNVERIFIED",
    "customer_ref": "UNVERIFIED",
    "state": "UNVERIFIED",
    "priority": "UNVERIFIED",
    "followup_on": "UNVERIFIED",
    "updated_at": "UNVERIFIED",
}

REQUIRED_CRM_FIELDS = tuple(CRM_FIELD_STATUS.keys())
REQUIRED_OTOBO_FIELDS = tuple(OTOBO_FIELD_STATUS.keys())
CROSS_SYSTEM_MAPPING_STATUS = "UNVERIFIED"


class UnverifiedFieldError(ValueError):
    pass


def require_verified(
    system: str,
    field: str,
    *,
    crm_status: Mapping[str, str] | None = None,
    otobo_status: Mapping[str, str] | None = None,
    cross_system_status: str | None = None,
) -> None:
    if system == "crm":
        table = CRM_FIELD_STATUS if crm_status is None else crm_status
        status = table.get(field) if isinstance(table, Mapping) else None
    elif system == "otobo":
        table = OTOBO_FIELD_STATUS if otobo_status is None else otobo_status
        status = table.get(field) if isinstance(table, Mapping) else None
    elif system == "crosswalk":
        status = (
            (CROSS_SYSTEM_MAPPING_STATUS if cross_system_status is None else cross_system_status)
            if field == "customer_link"
            else None
        )
    else:
        raise UnverifiedFieldError(f"unknown system {system!r}")
    if status != "VERIFIED_SCHEMA":
        raise UnverifiedFieldError(f"{system}.{field} is not VERIFIED_SCHEMA (status={status})")


def require_verified_for_readonly(
    *,
    crm_status: Mapping[str, str] | None = None,
    otobo_status: Mapping[str, str] | None = None,
    cross_system_status: str | None = None,
) -> None:
    """Ensure every CRM, OTOBO (C-TICKET-001), and crosswalk schema field is VERIFIED_SCHEMA."""
    for field in REQUIRED_CRM_FIELDS:
        require_verified("crm", field, crm_status=crm_status)
    for field in REQUIRED_OTOBO_FIELDS:
        require_verified("otobo", field, otobo_status=otobo_status)
    require_verified("crosswalk", "customer_link", cross_system_status=cross_system_status)
