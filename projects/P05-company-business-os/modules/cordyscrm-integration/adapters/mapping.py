"""Field status registry for the recovery adapters.

Only fields directly supported by the recovered CordysCRM OpenAPI are marked
VERIFIED_SCHEMA. OTOBO real fields remain UNVERIFIED because no original
GenericInterface/response schema is available.
"""
from __future__ import annotations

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
    "TicketID": "UNVERIFIED",
    "customer_ref": "UNVERIFIED",
    "state": "UNVERIFIED",
    "priority": "UNVERIFIED",
    "followup_on": "UNVERIFIED",
    "updated_at": "UNVERIFIED",
}

CROSS_SYSTEM_MAPPING_STATUS = "UNVERIFIED"


class UnverifiedFieldError(ValueError):
    pass


def require_verified(system: str, field: str) -> None:
    if system == "crm":
        status = CRM_FIELD_STATUS.get(field)
    elif system == "otobo":
        status = OTOBO_FIELD_STATUS.get(field)
    else:
        raise UnverifiedFieldError(f"unknown system {system!r}")
    if status != "VERIFIED_SCHEMA":
        raise UnverifiedFieldError(f"{system}.{field} is not VERIFIED_SCHEMA (status={status})")
