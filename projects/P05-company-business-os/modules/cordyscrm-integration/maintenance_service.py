"""Domain orchestration service for Company OS after-sales maintenance prioritization.

Directly consumes normalized domain objects (`CustomerPage`, `C-TICKET-001` `Ticket`
sequences, and `Crosswalk`) without detouring through historical `demo_*` compatibility
DTOs or dynamic `importlib` loading of `compatibility/followup_v0.py`.

Supports two explicit execution modes:
- `ExecutionMode.SYNTHETIC_OFFLINE` (default): accepts only synthetic fixtures or
  offline transports and emits `synthetic:...` provenance.
- `ExecutionMode.READONLY_VERIFIED`: fail-closed unless `require_verified_for_readonly`
  passes for all CRM, OTOBO (`C-TICKET-001`), and crosswalk fields AND an explicit
  `ReadonlyTransport` is injected; switches to desensitized `readonly_verified:...`
  provenance.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
import csv
from dataclasses import dataclass
from datetime import date, datetime, tzinfo
from enum import Enum
import json
from pathlib import Path
import re
from types import MappingProxyType
from typing import Any

from adapters.compat_bridge import C_TICKET_001_FIELD_PAIRS, NonSyntheticSourceError, SYNTHETIC_SOURCES
from adapters.crm_adapter import (
    MAX_LIST_PAGES,
    SOURCE_OFFLINE_TRANSPORT,
    SOURCE_READONLY_TRANSPORT,
    SOURCE_SYNTHETIC_FIXTURE,
    SOURCE_UNVERIFIED,
    SYNTHETIC_MARKER,
    CordysCRMAdapter,
    CustomerDetail,
    CustomerPage,
    CustomerSummary,
    IncompleteCustomerListError,
)
from adapters.mapping import require_verified_for_readonly
from adapters.transport import Transport, is_offline_transport, is_readonly_transport

STATES_OPEN = frozenset({"open", "pending"})
STATES_CLOSED = frozenset({"closed"})
CANONICAL_STATES = STATES_OPEN | STATES_CLOSED
CANONICAL_PRIORITIES = frozenset({"high", "normal", "low"})
RANKS = {"P1-优先联系": 0, "待人工核实": 1, "P2-正常跟进": 2, "P3-暂不需跟进": 3}

SOURCE_SYNTHETIC_CROSSWALK = "synthetic_crosswalk"
SOURCE_READONLY_VERIFIED = "readonly_verified"
SYNTHETIC_CROSSWALK_SOURCES = frozenset({
    SOURCE_SYNTHETIC_FIXTURE,
    SOURCE_OFFLINE_TRANSPORT,
    SOURCE_SYNTHETIC_CROSSWALK,
})

_TICKET_ATTRS = tuple(attr for _, attr in C_TICKET_001_FIELD_PAIRS)
_STRICT_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ISO_TIMESTAMP_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d{1,9})?)?(?:Z|[+-]\d{2}:\d{2})?$"
)


class ExecutionMode(str, Enum):
    """Dual-track execution mode for maintenance prioritization."""

    SYNTHETIC_OFFLINE = "SYNTHETIC_OFFLINE"
    READONLY_VERIFIED = "READONLY_VERIFIED"


class MaintenanceContractError(ValueError):
    """Domain contract violation in CustomerPage, Ticket, Crosswalk, or vocabulary inputs."""


class ExecutionModeError(ValueError):
    """Execution mode safety gate rejected the supplied transport or data source."""


def parse_controlled_date(
    value: Any,
    *,
    normalize_iso_timestamps: bool = False,
    timestamp_tz: tzinfo | None = None,
) -> date | None:
    """Parse strict `YYYY-MM-DD`, or controlled ISO-8601 timestamps when explicitly enabled.

    When `timestamp_tz` is supplied alongside `normalize_iso_timestamps=True`, offset-aware
    timestamps are converted to `timestamp_tz` before extracting the calendar date, whereas
    naive timestamps fail closed (`None`) because their source timezone is unverified.
    """
    if not isinstance(value, str) or not value:
        return None
    if _STRICT_DATE_RE.match(value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    if not normalize_iso_timestamps or not _ISO_TIMESTAMP_RE.match(value):
        return None
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    if timestamp_tz is not None:
        if dt.tzinfo is None:
            return None
        return dt.astimezone(timestamp_tz).date()
    return dt.date()


@dataclass(frozen=True)
class Crosswalk:
    """Explicit OTOBO `customer_ref` -> CRM `customer_id` mapping."""

    otobo_to_crm: Mapping[str, str]
    source: str = SOURCE_UNVERIFIED

    def __post_init__(self) -> None:
        if not isinstance(self.otobo_to_crm, Mapping):
            raise MaintenanceContractError("crosswalk requires a mapping of otobo_ref -> crm_id")
        if not isinstance(self.source, str) or not self.source.strip():
            raise MaintenanceContractError("crosswalk requires a non-empty source label")
        cleaned: dict[str, str] = {}
        for raw_otobo, raw_crm in self.otobo_to_crm.items():
            if not isinstance(raw_otobo, str) or not raw_otobo.strip():
                raise MaintenanceContractError("crosswalk otobo_customer_ref must be a non-empty string")
            if not isinstance(raw_crm, str) or not raw_crm.strip():
                raise MaintenanceContractError("crosswalk crm_customer_id must be a non-empty string")
            otobo_ref = raw_otobo.strip()
            crm_id = raw_crm.strip()
            if otobo_ref in cleaned:
                raise MaintenanceContractError(
                    f"duplicate/ambiguous OTOBO customer link {otobo_ref!r}"
                )
            cleaned[otobo_ref] = crm_id
        object.__setattr__(self, "otobo_to_crm", MappingProxyType(cleaned))

    @classmethod
    def from_mapping(
        cls,
        mapping: Mapping[str, str],
        *,
        source: str = SOURCE_UNVERIFIED,
    ) -> Crosswalk:
        return cls(otobo_to_crm=mapping, source=source)

    @classmethod
    def from_pairs(
        cls,
        pairs: Sequence[Mapping[str, Any]],
        *,
        crm_key: str = "crm_customer_id",
        otobo_key: str = "otobo_customer_ref",
        source: str = SOURCE_UNVERIFIED,
    ) -> Crosswalk:
        if not isinstance(pairs, (list, tuple)):
            raise MaintenanceContractError("crosswalk pairs must be a list or tuple")
        table: dict[str, str] = {}
        for idx, pair in enumerate(pairs):
            if not isinstance(pair, Mapping):
                raise MaintenanceContractError(f"crosswalk row {idx}: expected mapping object")
            raw_crm = pair.get(crm_key)
            raw_otobo = pair.get(otobo_key)
            if not isinstance(raw_crm, str) or not raw_crm.strip():
                raise MaintenanceContractError(
                    f"crosswalk row {idx}: required field {crm_key!r} missing/invalid"
                )
            if not isinstance(raw_otobo, str) or not raw_otobo.strip():
                raise MaintenanceContractError(
                    f"crosswalk row {idx}: required field {otobo_key!r} missing/invalid"
                )
            otobo_ref = raw_otobo.strip()
            crm_id = raw_crm.strip()
            if otobo_ref in table:
                raise MaintenanceContractError(
                    f"crosswalk row {idx}: duplicate/ambiguous OTOBO customer link {otobo_ref!r}"
                )
            table[otobo_ref] = crm_id
        return cls(otobo_to_crm=table, source=source)

    @classmethod
    def from_synthetic_fixture(cls, doc: Any) -> Crosswalk:
        """Load a validated Crosswalk from a marked synthetic crosswalk fixture."""
        if not isinstance(doc, Mapping) or doc.get("_fixture_marker") != SYNTHETIC_MARKER:
            raise MaintenanceContractError("crosswalk: must carry verified local synthetic-only marker")
        if "error" in doc or doc.get("status") in ("error", "ERROR", "failed"):
            raise MaintenanceContractError("crosswalk: synthetic fixture reports an error")
        if doc.get("rule_evidence") != "EXPLICIT_SYNTHETIC_CROSSWALK_ONLY":
            raise MaintenanceContractError("crosswalk: no approved mapping evidence")
        pairs = doc.get("pairs")
        if not isinstance(pairs, list):
            raise MaintenanceContractError("crosswalk: pairs must be a list")
        for idx, pair in enumerate(pairs):
            if not isinstance(pair, Mapping) or pair.get("source_note") != "fictional_explicit_link":
                raise MaintenanceContractError(f"crosswalk row {idx}: unsupported/non-synthetic link")
        return cls.from_pairs(
            pairs,
            crm_key="crm_demo_id",
            otobo_key="otobo_demo_ref",
            source=SOURCE_SYNTHETIC_CROSSWALK,
        )


@dataclass(frozen=True)
class TicketVocabularyMap:
    """Explicit mapping from upstream ticket state/priority values to local domain vocabulary."""

    state_map: Mapping[str, str]
    priority_map: Mapping[str, str]

    def __post_init__(self) -> None:
        if not isinstance(self.state_map, Mapping) or not isinstance(self.priority_map, Mapping):
            raise MaintenanceContractError("vocabulary requires state_map and priority_map mappings")
        for label, table, allowed in (
            ("states", self.state_map, CANONICAL_STATES),
            ("priorities", self.priority_map, CANONICAL_PRIORITIES),
        ):
            if not all(isinstance(k, str) and k and isinstance(v, str) and v for k, v in table.items()):
                raise MaintenanceContractError(f"vocabulary: bad {label} table")
            if not set(table.values()).issubset(allowed):
                raise MaintenanceContractError("vocabulary: invalid target state or priority")
        object.__setattr__(self, "state_map", MappingProxyType(dict(self.state_map)))
        object.__setattr__(self, "priority_map", MappingProxyType(dict(self.priority_map)))

    @classmethod
    def identity(cls) -> TicketVocabularyMap:
        return cls(
            state_map={s: s for s in CANONICAL_STATES},
            priority_map={p: p for p in CANONICAL_PRIORITIES},
        )

    @classmethod
    def from_synthetic_mapping(cls, cfg: Any) -> TicketVocabularyMap:
        """Build enum vocabulary map from a marked synthetic mapping fixture."""
        if not isinstance(cfg, Mapping) or cfg.get("_fixture_marker") != SYNTHETIC_MARKER:
            raise MaintenanceContractError("mapping config: must carry verified local synthetic-only marker")
        if cfg.get("mapping_evidence") != "SYNTHETIC_TEST_FIELDS_ONLY":
            raise MaintenanceContractError("mapping config: only synthetic-test field mappings are authorized")
        states = cfg.get("local_state_values")
        priorities = cfg.get("local_priority_values")
        if not isinstance(states, Mapping) or not isinstance(priorities, Mapping):
            raise MaintenanceContractError("mapping config: explicit local state/priority mappings required")
        return cls(state_map=states, priority_map=priorities)


@dataclass(frozen=True)
class MaintenanceReport:
    """Immutable domain prioritization result without `demo_*` intermediate DTOs."""

    mode: ExecutionMode
    as_of: date
    customers: list[dict[str, str | None]]
    tickets: list[dict[str, str | None]]
    rows: list[dict[str, str]]
    unmatched: list[dict[str, Any]]
    mapping_evidence: list[dict[str, Any]]
    warnings: list[dict[str, Any]]
    construction_quarantined: tuple[dict[str, Any], ...] = ()


def _validate_mode_and_sources(
    mode: ExecutionMode,
    page: CustomerPage,
    crosswalk: Crosswalk,
    *,
    transport: Transport | None,
    crm_field_status: Mapping[str, str] | None,
    otobo_field_status: Mapping[str, str] | None,
    cross_system_status: str | None,
) -> tuple[str, str, str]:
    if not isinstance(mode, ExecutionMode):
        raise ExecutionModeError(f"unsupported execution mode {mode!r}")
    if mode is ExecutionMode.SYNTHETIC_OFFLINE:
        if transport is not None and not is_offline_transport(transport):
            raise NonSyntheticSourceError("SYNTHETIC_OFFLINE refuses non-offline transport")
        if page.source not in SYNTHETIC_SOURCES:
            raise NonSyntheticSourceError(
                f"SYNTHETIC_OFFLINE refuses customer data from source {page.source!r}"
            )
        if crosswalk.source not in SYNTHETIC_CROSSWALK_SOURCES:
            raise NonSyntheticSourceError(
                f"SYNTHETIC_OFFLINE refuses crosswalk from source {crosswalk.source!r}"
            )
        return (
            "synthetic",
            "explicit_synthetic",
            "离线对应表没有确认该工单客户关系；不可推断客户归属",
        )

    # ExecutionMode.READONLY_VERIFIED: fail closed unless schema verification AND
    # explicit read-only transport AND verified sources all pass.
    require_verified_for_readonly(
        crm_status=crm_field_status,
        otobo_status=otobo_field_status,
        cross_system_status=cross_system_status,
    )
    if not is_readonly_transport(transport):
        raise ExecutionModeError(
            "READONLY_VERIFIED requires an explicitly injected ReadonlyTransport"
        )
    if page.source != SOURCE_READONLY_TRANSPORT:
        raise ExecutionModeError(
            f"READONLY_VERIFIED requires CustomerPage source {SOURCE_READONLY_TRANSPORT!r}, got {page.source!r}"
        )
    if crosswalk.source != SOURCE_READONLY_VERIFIED:
        raise ExecutionModeError(
            f"READONLY_VERIFIED requires Crosswalk source {SOURCE_READONLY_VERIFIED!r}, got {crosswalk.source!r}"
        )
    return (
        "readonly_verified",
        "explicit_verified",
        "显式对应表没有确认该工单客户关系；不可推断客户归属",
    )


def _optional_ticket_str(obj: Any, attr: str, idx: int, *, strip_blank: bool) -> str | None:
    value = getattr(obj, attr)
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise MaintenanceContractError(
            f"OTOBO ticket row {idx}: field {attr!r} must be a string or null"
        )
    if strip_blank and not value.strip():
        return None
    return value


def _record_fingerprint(ticket: Mapping[str, Any]) -> tuple[tuple[str, str], ...]:
    return tuple(
        (k, json.dumps(ticket.get(k), ensure_ascii=False, sort_keys=True))
        for k in ("ticket_id", "customer_ref", "state", "priority", "followup_on", "updated_at")
    )


def build_maintenance_report(
    page: CustomerPage,
    tickets: Sequence[Any],
    crosswalk: Crosswalk,
    as_of: date,
    *,
    mode: ExecutionMode = ExecutionMode.SYNTHETIC_OFFLINE,
    vocabulary: TicketVocabularyMap | None = None,
    normalize_iso_timestamps: bool = False,
    timestamp_tz: tzinfo | None = None,
    transport: Transport | None = None,
    crm_field_status: Mapping[str, str] | None = None,
    otobo_field_status: Mapping[str, str] | None = None,
    cross_system_status: str | None = None,
    delivery_ledger: Any = None,
    customer_details: Mapping[str, CustomerDetail] | None = None,
) -> MaintenanceReport:
    """Prioritize customer maintenance follow-ups directly from normalized domain objects."""
    if not isinstance(page, CustomerPage):
        raise TypeError("maintenance service requires a normalized CustomerPage")
    if not isinstance(crosswalk, Crosswalk):
        raise TypeError("maintenance service requires a Crosswalk domain object")
    if type(as_of) is not date:
        raise TypeError("as_of must be a datetime.date instance")
    if not isinstance(tickets, (list, tuple)):
        raise TypeError("tickets must be a list or tuple of C-TICKET-001 Ticket objects")

    provenance_prefix, crosswalk_tag, unmapped_reason = _validate_mode_and_sources(
        mode,
        page,
        crosswalk,
        transport=transport,
        crm_field_status=crm_field_status,
        otobo_field_status=otobo_field_status,
        cross_system_status=cross_system_status,
    )

    if delivery_ledger is not None:
        if not hasattr(delivery_ledger, "mode") or not hasattr(delivery_ledger, "customer_contexts") or not hasattr(delivery_ledger, "construction_ticket_owners"):
            raise TypeError("delivery_ledger must be a DeliveryLedger instance or None")
        if delivery_ledger.mode != mode:
            raise ExecutionModeError(
                f"delivery_ledger mode {delivery_ledger.mode!r} does not match execution mode {mode!r}"
            )

    if len(page.items) != page.total:
        raise IncompleteCustomerListError(
            f"maintenance service requires all customers: got {len(page.items)} of {page.total}"
        )

    customers: list[dict[str, str | None]] = []
    customer_map: dict[str, dict[str, str | None]] = {}
    for idx, item in enumerate(page.items):
        if not isinstance(item, CustomerSummary):
            raise TypeError(f"customer row {idx} must be a CustomerSummary")
        if not isinstance(item.id, str) or not item.id.strip():
            raise MaintenanceContractError(f"customer row {idx} requires non-empty id")
        cid = item.id.strip()
        if cid in customer_map:
            raise MaintenanceContractError(f"duplicate customer ID {cid!r}")
        if item.name is not None and not isinstance(item.name, str):
            raise MaintenanceContractError(f"customer row {idx} name must be string or null")
        clean_name = item.name if (isinstance(item.name, str) and item.name.strip()) else None
        record = {"customer_id": cid, "customer_name": clean_name}
        customers.append(record)
        customer_map[cid] = record

    if customer_details is not None:
        if not isinstance(customer_details, Mapping):
            raise TypeError("customer_details must be a Mapping of customer_id -> CustomerDetail")
        allowed_detail_sources = (
            SYNTHETIC_SOURCES
            if mode is ExecutionMode.SYNTHETIC_OFFLINE
            else frozenset({SOURCE_READONLY_TRANSPORT})
        )
        for key_cid, detail in customer_details.items():
            if not isinstance(detail, CustomerDetail):
                raise TypeError("customer_details values must be CustomerDetail instances")
            if detail.id != key_cid or key_cid not in customer_map:
                raise MaintenanceContractError(
                    f"customer_details entry {key_cid!r} does not match CustomerPage customer {detail.id!r}"
                )
            if detail.source not in allowed_detail_sources:
                raise ExecutionModeError(
                    f"customer detail {detail.id!r} source {detail.source!r} rejected under {mode.value}"
                )
            detail_name = detail.name if (isinstance(detail.name, str) and detail.name.strip()) else None
            if customer_map[key_cid]["customer_name"] is None and detail_name is not None:
                customer_map[key_cid]["customer_name"] = detail_name
            elif (
                customer_map[key_cid]["customer_name"] is not None
                and detail_name is not None
                and customer_map[key_cid]["customer_name"] != detail_name
            ):
                raise MaintenanceContractError(
                    f"customer {key_cid!r} list name conflicts with detail name"
                )

    for otobo_ref, crm_id in crosswalk.otobo_to_crm.items():
        if crm_id not in customer_map:
            raise MaintenanceContractError(
                f"crosswalk link {otobo_ref!r} -> {crm_id!r}: CRM customer {crm_id!r} missing"
            )

    vocab = vocabulary if vocabulary is not None else TicketVocabularyMap.identity()
    if not isinstance(vocab, TicketVocabularyMap):
        raise TypeError("vocabulary must be a TicketVocabularyMap or None")

    construction_owners: Mapping[str, str] = (
        delivery_ledger.construction_ticket_owners if delivery_ledger is not None else {}
    )

    normalized_tickets: list[dict[str, str | None]] = []
    by_customer: dict[str, list[dict[str, str | None]]] = defaultdict(list)
    unmatched: list[dict[str, Any]] = []
    quarantined_construction: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    seen_ticket_owners: dict[str, str | None] = {}

    for idx, t in enumerate(tickets):
        if isinstance(t, Mapping) or not all(hasattr(t, attr) for attr in _TICKET_ATTRS):
            raise TypeError(f"ticket row {idx} must be a normalized C-TICKET-001 Ticket object")
        raw_tid = getattr(t, "ticket_id")
        if not isinstance(raw_tid, str) or not raw_tid.strip():
            raise MaintenanceContractError(f"OTOBO ticket row {idx}: ticket_id missing/invalid")
        tid = raw_tid.strip()
        raw_ref = _optional_ticket_str(t, "customer_ref", idx, strip_blank=True)
        if tid in seen_ticket_owners and seen_ticket_owners[tid] != raw_ref:
            raise MaintenanceContractError(
                f"OTOBO ticket row {idx}: same ticket identifier {tid!r} with conflicting customer owner; refuse cross-customer merge"
            )
        seen_ticket_owners[tid] = raw_ref

        mapped_crm_id = crosswalk.otobo_to_crm.get(raw_ref) if raw_ref is not None else None
        raw_state = _optional_ticket_str(t, "state", idx, strip_blank=True)
        raw_priority = _optional_ticket_str(t, "priority", idx, strip_blank=True)
        state = vocab.state_map.get(raw_state) if raw_state is not None else None
        pri = vocab.priority_map.get(raw_priority) if raw_priority is not None else None
        followup_on = _optional_ticket_str(t, "followup_on", idx, strip_blank=False)
        updated_at = _optional_ticket_str(t, "updated_at", idx, strip_blank=False)

        if tid in construction_owners:
            expected_crm = construction_owners[tid]
            if mapped_crm_id is not None and mapped_crm_id != expected_crm:
                raise MaintenanceContractError(
                    f"construction ticket {tid!r} mapped customer {mapped_crm_id!r} conflicts with delivery project customer {expected_crm!r}"
                )
            quarantined_construction.append({
                "input_index": idx,
                "ticket_id": tid,
                "crm_customer_id": expected_crm,
                "reason": "C-DELIVERY-001 施工阶段工单已与售后维保工单隔离，不计入售后维保逾期",
            })
            warnings.append({
                "record_index": idx,
                "ticket_id": tid,
                "kind": "construction_ticket_excluded",
                "crm_customer_id": expected_crm,
            })
            continue

        ticket_record = {
            "ticket_id": tid,
            "customer_ref": mapped_crm_id,
            "state": state,
            "priority": pri,
            "followup_on": followup_on,
            "updated_at": updated_at,
        }
        normalized_tickets.append(ticket_record)
        evidence.append({
            "record_index": idx,
            "source": f"{provenance_prefix}:OTOBO/{tid}",
            "otobo_customer_ref": raw_ref,
            "mapped_crm_customer_id": mapped_crm_id,
            "crosswalk_evidence": crosswalk_tag if mapped_crm_id is not None else "unmapped",
            "source_state": raw_state,
            "mapped_local_state": state,
            "source_priority": raw_priority,
            "mapped_local_priority": pri,
        })
        if mapped_crm_id is None:
            warnings.append({
                "record_index": idx,
                "ticket_id": tid,
                "kind": "customer_crosswalk_missing",
                "source_ref": raw_ref,
            })
            unmatched.append({
                "input_index": idx,
                "ticket_id": tid,
                "customer_ref": raw_ref or "[MISSING]",
                "source_otobo_customer_ref": raw_ref,
                "reason": unmapped_reason,
            })
        else:
            by_customer[mapped_crm_id].append(ticket_record)

        if state is None:
            warnings.append({
                "record_index": idx,
                "ticket_id": tid,
                "kind": "state_unknown",
                "raw_value": raw_state,
            })
        if pri is None:
            warnings.append({
                "record_index": idx,
                "ticket_id": tid,
                "kind": "priority_unknown",
                "raw_value": raw_priority,
            })
        if followup_on is None:
            warnings.append({
                "record_index": idx,
                "ticket_id": tid,
                "kind": "followup_date_missing",
            })

    rows: list[dict[str, str]] = []
    for cid, c in customer_map.items():
        original = by_customer.get(cid, [])
        by_id: dict[str, list[dict[str, str | None]]] = defaultdict(list)
        for t_rec in original:
            by_id[t_rec["ticket_id"]].append(t_rec)  # type: ignore[index]

        selected: list[dict[str, str | None]] = []
        conflict_ids: list[str] = []
        duplicate_ids: list[str] = []
        for tid in sorted(by_id):
            versions = by_id[tid]
            signatures = {_record_fingerprint(v) for v in versions}
            if len(signatures) > 1:
                conflict_ids.append(tid)
                continue
            if len(versions) > 1:
                duplicate_ids.append(tid)
            selected.append(versions[0])

        issues: list[str] = []
        reasons: list[str] = []
        open_tickets: list[dict[str, str | None]] = []
        closed_count = 0
        high_ids: list[str] = []
        overdue_ids: list[str] = []
        visible_tickets: list[str] = []

        if conflict_ids:
            issues.append("同工单多版本状态冲突：" + ",".join(conflict_ids) + "；未自动选定当前状态")
            reasons.append("工单冲突需核实")
            visible_tickets.extend(f"{tid}(冲突)" for tid in conflict_ids)
        if duplicate_ids:
            reasons.append("完全重复工单已去重：" + ",".join(duplicate_ids))

        for t_rec in selected:
            tid = t_rec["ticket_id"]  # type: ignore[assignment]
            state = t_rec.get("state")
            pri = t_rec.get("priority")
            followup_raw = t_rec.get("followup_on")
            due = parse_controlled_date(
                followup_raw,
                normalize_iso_timestamps=normalize_iso_timestamps,
                timestamp_tz=timestamp_tz,
            )
            updated_raw = t_rec.get("updated_at")
            updated = parse_controlled_date(
                updated_raw,
                normalize_iso_timestamps=normalize_iso_timestamps,
                timestamp_tz=timestamp_tz,
            )
            visible_tickets.append(f"{tid}({state or '未知'}/{pri or '未知'})")
            if state not in CANONICAL_STATES:
                issues.append(f"{tid} 状态未知或未映射")
                continue
            if not updated:
                issues.append(f"{tid} 数据更新时间缺失/无效")
            elif updated > as_of:
                issues.append(f"{tid} 数据更新时间位于未来")
            elif (as_of - updated).days > 14:
                issues.append(f"{tid} 数据较旧，当前状态待核实")
            if followup_raw not in (None, "") and due is None:
                issues.append(f"{tid} 跟进日期格式无效")
            if state in STATES_CLOSED:
                closed_count += 1
                if due is not None:
                    issues.append(f"{tid} 已关闭但仍存在跟进日期，需人工确认")
                continue
            open_tickets.append(t_rec)
            if pri not in CANONICAL_PRIORITIES:
                issues.append(f"{tid} 优先级缺失或未知")
            elif pri == "high":
                high_ids.append(tid)
            if followup_raw in (None, ""):
                issues.append(f"{tid} 跟进日期未提供（不推断逾期）")
            elif due and due < as_of:
                overdue_ids.append(tid)
            if due and due >= as_of:
                reasons.append(f"{tid} 已知跟进日期：{due.isoformat()}")

        if not original:
            issues.append("无关联工单；不代表无维保事项")
        if not selected and not conflict_ids:
            issues.append("缺少可核实工单状态")

        d_ctx = (
            delivery_ledger.customer_contexts.get(cid)
            if delivery_ledger is not None
            else None
        )
        if d_ctx is not None and d_ctx.review_issues:
            issues.extend(d_ctx.review_issues)

        hard_uncertainty = (
            bool(conflict_ids)
            or not original
            or (d_ctx is not None and bool(d_ctx.review_issues))
            or any(
                phrase in issue
                for issue in issues
                for phrase in (
                    "状态未知",
                    "优先级缺失",
                    "数据更新时间缺失",
                    "数据较旧",
                    "位于未来",
                    "日期格式无效",
                    "已关闭但仍存在",
                )
            )
        )
        if hard_uncertainty:
            level = "待人工核实"
            reasons.append("数据不足或存在冲突，不能可信排序")
            action = "先核对工单关联、当前状态及缺失字段；确认后再安排跟进"
        elif high_ids or overdue_ids:
            level = "P1-优先联系"
            if high_ids:
                reasons.append("未解决且明确标为高优先级：" + ",".join(high_ids))
            if overdue_ids:
                reasons.append("未解决且明确跟进日期已过：" + ",".join(overdue_ids))
            action = "由负责人核实情况并优先联系客户；不要自动发送消息"
        elif open_tickets:
            level = "P2-正常跟进"
            if len(open_tickets) >= 2:
                reasons.append(f"有 {len(open_tickets)} 张未解决工单（不等于紧急）")
            else:
                reasons.append("有 1 张未解决工单；未发现高优先级或已知逾期依据")
            action = "核对未解决工单与下一步计划，按人工确认结果跟进"
        else:
            level = "P3-暂不需跟进"
            reasons.append("已关联工单均明确为已关闭，未发现待跟进依据")
            action = "暂不安排工单催办；维保合同与客户关系状态另行确认"

        status = f"已关联 {len(selected)} 张可去重工单；未解决 {len(open_tickets)}；已关闭 {closed_count}"
        if conflict_ids:
            status += f"；冲突 {len(conflict_ids)} 张未计数"
        if d_ctx is not None and d_ctx.window_status == "ACTIVE":
            status += f"；{d_ctx.service_note}"
            issues.append("需人工确认客户负责人")
        else:
            status += f"；{d_ctx.service_note if d_ctx is not None else '维保合同有效性未提供'}"
            issues.append("需人工确认实际维保合同及客户负责人")

        rows.append({
            "customer_id": cid,
            "customer_name": c["customer_name"] or "[未提供名称]",
            "service_known": status,
            "ticket_evidence": ", ".join(sorted(visible_tickets)) or "无已关联工单",
            "priority": level,
            "derived_reason": "；".join(dict.fromkeys(reasons)),
            "suggested_action": action,
            "review_needed": "；".join(dict.fromkeys(issues)),
            "provenance": (
                f"{provenance_prefix}:CRM/{cid} ; "
                f"{provenance_prefix}:OTOBO/{','.join(sorted(by_id)) or 'none'}"
            ),
        })

    rows.sort(key=lambda row: (RANKS[row["priority"]], row["customer_id"]))
    return MaintenanceReport(
        mode=mode,
        as_of=as_of,
        customers=customers,
        tickets=normalized_tickets,
        rows=rows,
        unmatched=unmatched,
        mapping_evidence=evidence,
        warnings=warnings,
        construction_quarantined=tuple(quarantined_construction),
    )


def build_maintenance_report_from_crm(
    adapter: CordysCRMAdapter,
    tickets: Sequence[Any],
    crosswalk: Crosswalk,
    as_of: date,
    *,
    page_size: int = 20,
    max_pages: int = MAX_LIST_PAGES,
    mode: ExecutionMode = ExecutionMode.SYNTHETIC_OFFLINE,
    vocabulary: TicketVocabularyMap | None = None,
    normalize_iso_timestamps: bool = False,
    timestamp_tz: tzinfo | None = None,
    crm_field_status: Mapping[str, str] | None = None,
    otobo_field_status: Mapping[str, str] | None = None,
    cross_system_status: str | None = None,
    delivery_ledger: Any = None,
    include_customer_details: bool = False,
) -> MaintenanceReport:
    """Read all customers via `CordysCRMAdapter` and run domain maintenance prioritization."""
    if not isinstance(adapter, CordysCRMAdapter):
        raise TypeError("adapter must be a CordysCRMAdapter")
    if mode is ExecutionMode.READONLY_VERIFIED:
        require_verified_for_readonly(
            crm_status=crm_field_status,
            otobo_status=otobo_field_status,
            cross_system_status=cross_system_status,
        )
        if not is_readonly_transport(adapter.transport):
            raise ExecutionModeError(
                "READONLY_VERIFIED requires CordysCRMAdapter configured with ReadonlyTransport"
            )
    elif mode is ExecutionMode.SYNTHETIC_OFFLINE:
        if not is_offline_transport(adapter.transport):
            raise NonSyntheticSourceError(
                "SYNTHETIC_OFFLINE refuses CordysCRMAdapter with non-offline transport"
            )
    else:
        raise ExecutionModeError(f"unsupported execution mode {mode!r}")

    page = adapter.list_all_customers(page_size=page_size, max_pages=max_pages)
    details_map: dict[str, CustomerDetail] | None = None
    if include_customer_details:
        details_map = {item.id: adapter.get_customer(item.id) for item in page.items}

    return build_maintenance_report(
        page,
        tickets,
        crosswalk,
        as_of,
        mode=mode,
        vocabulary=vocabulary,
        normalize_iso_timestamps=normalize_iso_timestamps,
        timestamp_tz=timestamp_tz,
        transport=adapter.transport,
        crm_field_status=crm_field_status,
        otobo_field_status=otobo_field_status,
        cross_system_status=cross_system_status,
        delivery_ledger=delivery_ledger,
        customer_details=details_map,
    )


def _escape_md(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def write_maintenance_outputs(report: MaintenanceReport, dest: Path) -> None:
    """Export CSV, Markdown, unmatched tickets JSON, and mode-aware audit evidence."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    columns = [
        "customer_id",
        "customer_name",
        "service_known",
        "ticket_evidence",
        "priority",
        "derived_reason",
        "suggested_action",
        "review_needed",
        "provenance",
    ]
    with (dest / "followup_list.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        writer.writerows(report.rows)
    with (dest / "unmatched_tickets.json").open("w", encoding="utf-8") as f:
        json.dump(report.unmatched, f, indent=2, ensure_ascii=False)

    is_readonly = report.mode is ExecutionMode.READONLY_VERIFIED
    title = (
        "# 维保客户跟进优先级清单（受控只读已核验模式，脱敏溯源）"
        if is_readonly
        else "# 维保客户跟进优先级清单 v0（合成数据，仅内部演示）"
    )
    date_note = (
        f"核对日期：{report.as_of.isoformat()}（受控只读核对基准日）"
        if is_readonly
        else f"核对日期：{report.as_of.isoformat()}（固定测试基准日，非生产时间）"
    )
    banner = (
        "**注意：** 本清单基于已核验只读契约与显式客户对应表生成，溯源列仅记录脱敏系统标识；建议动作必须人工复核，禁止自动外发客户消息。"
        if is_readonly
        else "**注意：** 客户、工单、服务状态均是模拟数据。优先级是离线规则推导，不是业务系统中的既有优先级；建议动作必须人工复核。"
    )
    lines = [
        title,
        "",
        date_note,
        "",
        banner,
        "",
        "| 客户标识 | 已知服务情况 | 关联工单与状态 | 跟进优先级 | 推导依据 | 建议动作 | 待人工确认 | 来源 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for row in report.rows:
        vals = [
            row[k]
            for k in (
                "customer_id",
                "service_known",
                "ticket_evidence",
                "priority",
                "derived_reason",
                "suggested_action",
                "review_needed",
                "provenance",
            )
        ]
        lines.append("| " + " | ".join(map(_escape_md, vals)) + " |")
    lines += ["", "## 未匹配工单（不自动猜测客户关系）", ""]
    if report.unmatched:
        for item in report.unmatched:
            lines.append(
                f"- `{_escape_md(item['ticket_id'])}`：{_escape_md(item['reason'])}"
                f"（输入行 {item['input_index']}；关联标识 {_escape_md(item['customer_ref'])}）"
            )
    else:
        lines.append("无")
    lines += [
        "",
        "## 解释与边界",
        "",
        "- 客户和工单只按显式对应表（`Crosswalk`）中的 `customer_id` 与 `customer_ref` 关联，不按客户名称猜测。",
        "- `P1/P2/P3/待人工核实` 是领域编排规则，不是未核实的外部业务系统默认优先级；建议动作须经人工确认。",
        "- 旧数据、工单冲突、关键字段缺失均显式提示，不擅自取最新或当作正常。",
        "- 不代表已确认维保合同有效、应收款或具体回款日期；禁止自动消息发送。",
        "",
    ]
    (dest / "followup_list.md").write_text("\n".join(lines), encoding="utf-8")

    evidence_status = "VERIFIED_SCHEMA" if is_readonly else "UNVERIFIED"
    (dest / "mapping_evidence.json").write_text(
        json.dumps(
            {
                "mode": report.mode.value,
                "real_backend_field_mapping": evidence_status,
                "cross_system_real_customer_join": evidence_status,
                "records": report.mapping_evidence,
                "warnings": report.warnings,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
