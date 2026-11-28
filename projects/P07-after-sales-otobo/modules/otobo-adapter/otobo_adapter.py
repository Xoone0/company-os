"""Minimal OTOBO adapter with fail-closed contract handling.

No real OTOBO GenericInterface contract is available in the accessible
sources. Therefore operation paths must be supplied explicitly by a caller
who owns verified contract evidence. The synthetic fixture path is supported
for offline tests only and is never treated as a real API schema.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, tzinfo
import re
from typing import Any
from urllib.parse import quote

SYNTHETIC_MARKER = "COMPANY_OS_SYNTHETIC_ONLY_V0"
_STRICT_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ISO_TIMESTAMP_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?(?:Z|[+-]\d{2}:\d{2})?$"
)


class ContractUnavailableError(ValueError):
    """Operation path/schema is not verified in accessible evidence."""


def normalize_iso_timestamp_to_date(
    value: Any,
    *,
    normalize_iso_timestamps: bool = False,
    timestamp_tz: tzinfo | None = None,
) -> Any:
    """Normalize valid ISO-8601 timestamps to YYYY-MM-DD when explicitly enabled.

    Invalid strings, timezone-ambiguous naive timestamps (when timestamp_tz is set),
    or non-strings are returned unchanged so downstream contract checks fail closed.
    """
    if not normalize_iso_timestamps or not isinstance(value, str) or not value:
        return value
    if _STRICT_DATE_RE.match(value):
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            return value
    if not _ISO_TIMESTAMP_RE.match(value):
        return value
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return value
    if timestamp_tz is not None:
        if dt.tzinfo is None:
            return value
        return dt.astimezone(timestamp_tz).date().isoformat()
    return dt.date().isoformat()


@dataclass(frozen=True)
class Ticket:
    ticket_id: str
    customer_ref: str | None = None
    state: str | None = None
    priority: str | None = None
    followup_on: str | None = None
    updated_at: str | None = None


@dataclass(frozen=True)
class ManualReview:
    reason: str
    ticket_id: str | None = None
    customer_ref: str | None = None


class OTOBOAdapter:
    """Offline adapter; no default real paths are guessed."""

    def __init__(self):
        pass

    def search_request(self, contract: dict, params: dict | None = None) -> dict:
        if not isinstance(contract, dict):
            raise ContractUnavailableError("explicit OTOBO contract is required")
        if contract.get("status") not in ("PARTIAL", "VERIFIED"):
            raise ContractUnavailableError("OTOOBO search contract status is not PARTIAL/VERIFIED")
        path = contract.get("search_path")
        if not isinstance(path, str) or not path.startswith("/"):
            raise ContractUnavailableError("OTOOBO search_path is unavailable")
        return {"method": "GET", "path": path, "params": dict(params or {})}

    def get_request(self, contract: dict, ticket_id: str) -> dict:
        if not isinstance(contract, dict):
            raise ContractUnavailableError("explicit OTOBO contract is required")
        if contract.get("status") not in ("PARTIAL", "VERIFIED"):
            raise ContractUnavailableError("OTOOBO get contract status is not PARTIAL/VERIFIED")
        path = contract.get("get_path")
        if not isinstance(path, str) or not path.startswith("/") or "{ticket_id}" not in path:
            raise ContractUnavailableError("OTOOBO get_path is unavailable/unknown")
        if not isinstance(ticket_id, str) or not ticket_id.strip():
            raise ContractUnavailableError("ticket_id must be non-empty")
        encoded_tid = quote(ticket_id.strip(), safe="")
        return {"method": "GET", "path": path.replace("{ticket_id}", encoded_tid), "params": {}}

    def normalize_search_response(
        self,
        payload: Any,
        *,
        normalize_iso_timestamps: bool = False,
        timestamp_tz: tzinfo | None = None,
    ) -> list[Ticket]:
        if not isinstance(payload, dict) or payload.get("_fixture_marker") != SYNTHETIC_MARKER:
            raise ContractUnavailableError(
                "real OTOBO response schema is unavailable; only marked synthetic fixtures are accepted")
        records = payload.get("demo_ticket_records")
        if not isinstance(records, list):
            raise ContractUnavailableError("synthetic OTOBO fixture requires demo_ticket_records")
        out: list[Ticket] = []
        for idx, row in enumerate(records):
            if not isinstance(row, dict):
                raise ContractUnavailableError(f"ticket row {idx} must be an object")
            tid = row.get("demo_ticket_key")
            if not isinstance(tid, str) or not tid.strip():
                raise ContractUnavailableError(f"ticket row {idx} requires demo_ticket_key")
            followup_on = normalize_iso_timestamp_to_date(
                row.get("demo_followup_day"),
                normalize_iso_timestamps=normalize_iso_timestamps,
                timestamp_tz=timestamp_tz,
            )
            updated_at = normalize_iso_timestamp_to_date(
                row.get("demo_record_update_day"),
                normalize_iso_timestamps=normalize_iso_timestamps,
                timestamp_tz=timestamp_tz,
            )
            out.append(Ticket(
                ticket_id=tid.strip(),
                customer_ref=row.get("demo_otobo_customer_key"),
                state=row.get("demo_ticket_state"),
                priority=row.get("demo_ticket_priority"),
                followup_on=followup_on,
                updated_at=updated_at,
            ))
        return out

    def link_customer(self, ticket: Ticket, crosswalk: dict[str, str] | None) -> str | ManualReview:
        """Only explicit crosswalk links are accepted; no name/fuzzy matching."""
        if ticket.customer_ref and crosswalk and ticket.customer_ref in crosswalk:
            return crosswalk[ticket.customer_ref]
        return ManualReview(
            reason="OTOBO customer_ref has no explicit crosswalk to CRM customer ID",
            ticket_id=ticket.ticket_id,
            customer_ref=ticket.customer_ref,
        )
