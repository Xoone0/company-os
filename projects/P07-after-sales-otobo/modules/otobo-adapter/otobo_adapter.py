"""Minimal OTOBO adapter with fail-closed contract handling.

No real OTOBO GenericInterface contract is available in the accessible
sources. Therefore operation paths must be supplied explicitly by a caller
who owns verified contract evidence. The synthetic fixture path is supported
for offline tests only and is never treated as a real API schema.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, tzinfo
import re
from typing import Any
from urllib.parse import quote

SYNTHETIC_MARKER = "COMPANY_OS_SYNTHETIC_ONLY_V0"
_STRICT_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ISO_TIMESTAMP_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d{1,9})?)?(?:Z|[+-]\d{2}:\d{2})?$"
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


def _require_marked_envelope(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict) or payload.get("_fixture_marker") != SYNTHETIC_MARKER:
        raise ContractUnavailableError(
            "real OTOBO response schema is unavailable; only marked synthetic fixtures are accepted"
        )
    if "error" in payload or payload.get("status") in ("error", "ERROR", "failed"):
        raise ContractUnavailableError(
            "OTOBO upstream error envelope cannot be normalized into Ticket business records"
        )
    return payload


def _normalize_ticket_row(
    row: Any,
    label: str,
    *,
    normalize_iso_timestamps: bool,
    timestamp_tz: tzinfo | None,
) -> Ticket:
    if not isinstance(row, dict):
        raise ContractUnavailableError(f"{label} must be an object")
    tid = row.get("demo_ticket_key")
    if not isinstance(tid, str) or not tid.strip():
        raise ContractUnavailableError(f"{label} requires demo_ticket_key")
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
    return Ticket(
        ticket_id=tid.strip(),
        customer_ref=row.get("demo_otobo_customer_key"),
        state=row.get("demo_ticket_state"),
        priority=row.get("demo_ticket_priority"),
        followup_on=followup_on,
        updated_at=updated_at,
    )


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
            raise ContractUnavailableError("OTOBO search contract status is not PARTIAL/VERIFIED")
        path = contract.get("search_path")
        if not isinstance(path, str) or not path.startswith("/") or path.startswith("//"):
            raise ContractUnavailableError("OTOBO search_path is unavailable")
        return {"method": "GET", "path": path, "params": dict(params or {})}

    def get_request(self, contract: dict, ticket_id: str) -> dict:
        if not isinstance(contract, dict):
            raise ContractUnavailableError("explicit OTOBO contract is required")
        if contract.get("status") not in ("PARTIAL", "VERIFIED"):
            raise ContractUnavailableError("OTOBO get contract status is not PARTIAL/VERIFIED")
        path = contract.get("get_path")
        if (
            not isinstance(path, str)
            or not path.startswith("/")
            or path.startswith("//")
            or "{ticket_id}" not in path
        ):
            raise ContractUnavailableError("OTOBO get_path is unavailable/unknown")
        if not isinstance(ticket_id, str) or not ticket_id.strip():
            raise ContractUnavailableError("ticket_id must be non-empty")
        clean_tid = ticket_id.strip()
        if clean_tid in {".", ".."}:
            raise ContractUnavailableError("ticket_id must not be a dot-segment")
        encoded_tid = quote(clean_tid, safe="")
        return {"method": "GET", "path": path.replace("{ticket_id}", encoded_tid), "params": {}}

    def normalize_search_response(
        self,
        payload: Any,
        *,
        normalize_iso_timestamps: bool = False,
        timestamp_tz: tzinfo | None = None,
    ) -> list[Ticket]:
        doc = _require_marked_envelope(payload)
        records = doc.get("demo_ticket_records")
        if not isinstance(records, list):
            raise ContractUnavailableError("synthetic OTOBO fixture requires demo_ticket_records")
        return [
            _normalize_ticket_row(
                row,
                f"ticket row {idx}",
                normalize_iso_timestamps=normalize_iso_timestamps,
                timestamp_tz=timestamp_tz,
            )
            for idx, row in enumerate(records)
        ]

    def normalize_get_response(
        self,
        payload: Any,
        *,
        normalize_iso_timestamps: bool = False,
        timestamp_tz: tzinfo | None = None,
    ) -> Ticket:
        doc = _require_marked_envelope(payload)
        record = doc.get("demo_ticket_record")
        if not isinstance(record, dict):
            raise ContractUnavailableError("synthetic OTOBO get fixture requires demo_ticket_record object")
        return _normalize_ticket_row(
            record,
            "ticket detail",
            normalize_iso_timestamps=normalize_iso_timestamps,
            timestamp_tz=timestamp_tz,
        )

    def link_customer(self, ticket: Ticket, crosswalk: Mapping[str, str] | None) -> str | ManualReview:
        """Only explicit crosswalk links are accepted; no name/fuzzy matching."""
        ref = ticket.customer_ref
        if isinstance(ref, str) and ref.strip() and isinstance(crosswalk, Mapping) and ref in crosswalk:
            mapped = crosswalk[ref]
            if isinstance(mapped, str) and mapped.strip():
                return mapped.strip()
        return ManualReview(
            reason="OTOBO customer_ref has no explicit crosswalk to CRM customer ID",
            ticket_id=ticket.ticket_id,
            customer_ref=ref if isinstance(ref, str) or ref is None else str(ref),
        )
