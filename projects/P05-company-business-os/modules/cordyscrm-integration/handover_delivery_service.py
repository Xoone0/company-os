"""Offline contract validators and D2->D3->D1/D4 transition guards for Company OS.

Implements fail-closed validation and transition rules for:
- `C-HANDOVER-001` (`Sales Agent` -> `Project Agent` signing handover)
- `C-DELIVERY-001` (`Project Agent` <-> `Technical Agent` project delivery &
  acceptance-to-maintenance transition, including construction-ticket quarantine
  and maintenance-window eligibility)
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, tzinfo
from types import MappingProxyType
from typing import Any

from adapters.crm_adapter import (
    SOURCE_READONLY_TRANSPORT,
    SOURCE_SYNTHETIC_FIXTURE,
    SOURCE_UNVERIFIED,
    SYNTHETIC_MARKER,
)
from maintenance_service import (
    SOURCE_READONLY_VERIFIED,
    ExecutionMode,
    ExecutionModeError,
    parse_controlled_date,
)

CANONICAL_CONTRACT_STATUSES = frozenset({"signed", "pending_approval", "void", "unknown"})
CANONICAL_DELIVERY_STAGES = frozenset({
    "planned",
    "in_construction",
    "pending_acceptance",
    "accepted",
    "on_hold",
})


class HandoverContractError(ValueError):
    """Raised when a C-HANDOVER-001 payload violates structural or safety guardrails."""


class DeliveryContractError(ValueError):
    """Raised when a C-DELIVERY-001 payload violates structural or cross-contract guardrails."""


def _require_contract_dict(payload: Any, label: str, *, mode: ExecutionMode) -> Mapping[str, Any]:
    if not isinstance(payload, Mapping):
        err_cls = HandoverContractError if "handover" in label else DeliveryContractError
        raise err_cls(f"{label}: payload must be a mapping object")
    err_cls = HandoverContractError if "handover" in label else DeliveryContractError
    if "error" in payload or payload.get("status") in ("error", "ERROR", "failed"):
        raise err_cls(f"{label}: upstream error envelope rejected")
    if mode is ExecutionMode.SYNTHETIC_OFFLINE:
        if payload.get("_fixture_marker") != SYNTHETIC_MARKER:
            raise err_cls(f"{label}: missing or invalid synthetic _fixture_marker")
    elif mode is ExecutionMode.READONLY_VERIFIED:
        if "_fixture_marker" in payload:
            raise err_cls(f"{label}: READONLY_VERIFIED refuses synthetic-marked payload")
    else:
        raise ExecutionModeError(f"unsupported execution mode {mode!r}")
    return payload


def _required_str(obj: Mapping[str, Any], key: str, label: str, err_cls: type[ValueError]) -> str:
    val = obj.get(key)
    if not isinstance(val, str) or not val.strip():
        raise err_cls(f"{label}: required field {key!r} must be a non-empty string")
    return val.strip()


def _optional_str(
    obj: Mapping[str, Any],
    key: str,
    label: str,
    err_cls: type[ValueError],
    *,
    strip_blank: bool = True,
) -> str | None:
    val = obj.get(key)
    if val is None or val == "":
        return None
    if not isinstance(val, str):
        raise err_cls(f"{label}: optional field {key!r} must be string or null")
    if strip_blank and not val.strip():
        return None
    return val.strip() if strip_blank else val


@dataclass(frozen=True)
class HandoverRecord:
    """Validated C-HANDOVER-001 domain record."""

    handover_id: str
    crm_customer_id: str
    contract_ref: str
    contract_status: str
    signed_on: str | None = None
    from_role: str = "Sales Agent"
    to_role: str = "Project Agent"
    scope_summary_ref: str | None = None
    maintenance_clause_present: bool | None = None
    source: str = SOURCE_UNVERIFIED


@dataclass(frozen=True)
class HandoverAssessment:
    """Fail-closed gate assessment for transitioning D2 signing handover into D3 delivery."""

    handover_id: str
    crm_customer_id: str
    eligible_for_delivery: bool
    status: str  # "APPROVED_FOR_DELIVERY" | "MANUAL_REVIEW"
    reasons: tuple[str, ...]
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class DeliveryRecord:
    """Validated C-DELIVERY-001 domain record."""

    project_id: str
    handover_id: str
    crm_customer_id: str
    delivery_stage: str
    construction_ticket_refs: tuple[str, ...] = ()
    acceptance_ref: str | None = None
    accepted_on: str | None = None
    maintenance_start_on: str | None = None
    maintenance_end_on: str | None = None
    archive_handoff_ref: str | None = None
    source: str = SOURCE_UNVERIFIED


@dataclass(frozen=True)
class CustomerMaintenanceContext:
    """Evaluated D2+D3 maintenance contract window context for a single CRM customer."""

    crm_customer_id: str
    window_status: str  # "ACTIVE" | "EXPIRED" | "NOT_STARTED" | "UNVERIFIED"
    service_note: str
    review_issues: tuple[str, ...]
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class DeliveryLedger:
    """Cross-checked D2+D3 ledger consumed optionally by `maintenance_service.py`."""

    mode: ExecutionMode
    handovers: Mapping[str, HandoverRecord]
    deliveries: Mapping[str, DeliveryRecord]
    handover_assessments: Mapping[str, HandoverAssessment]
    customer_contexts: Mapping[str, CustomerMaintenanceContext]
    construction_ticket_owners: Mapping[str, str]

    @classmethod
    def build(
        cls,
        handover_records: Sequence[HandoverRecord],
        delivery_records: Sequence[DeliveryRecord],
        *,
        known_customer_ids: set[str] | frozenset[str],
        as_of: date,
        mode: ExecutionMode = ExecutionMode.SYNTHETIC_OFFLINE,
        normalize_iso_timestamps: bool = False,
        timestamp_tz: tzinfo | None = None,
    ) -> DeliveryLedger:
        if type(as_of) is not date:
            raise TypeError("as_of must be a datetime.date instance")
        if not isinstance(mode, ExecutionMode):
            raise ExecutionModeError(f"unsupported execution mode {mode!r}")
        expected_source = (
            SOURCE_SYNTHETIC_FIXTURE
            if mode is ExecutionMode.SYNTHETIC_OFFLINE
            else SOURCE_READONLY_VERIFIED
        )

        handover_map: dict[str, HandoverRecord] = {}
        assessments: dict[str, HandoverAssessment] = {}
        by_customer_handovers: dict[str, list[HandoverRecord]] = {}
        for h in handover_records:
            if not isinstance(h, HandoverRecord):
                raise TypeError("handover_records must contain HandoverRecord instances")
            if h.source != expected_source:
                raise ExecutionModeError(
                    f"handover {h.handover_id!r} source {h.source!r} does not match {expected_source!r}"
                )
            if h.handover_id in handover_map:
                raise HandoverContractError(f"duplicate handover_id {h.handover_id!r}")
            handover_map[h.handover_id] = h
            assessments[h.handover_id] = assess_handover_for_delivery(
                h,
                known_customer_ids=known_customer_ids,
                as_of=as_of,
                normalize_iso_timestamps=normalize_iso_timestamps,
                timestamp_tz=timestamp_tz,
            )
            by_customer_handovers.setdefault(h.crm_customer_id, []).append(h)

        delivery_map: dict[str, DeliveryRecord] = {}
        by_customer_deliveries: dict[str, list[DeliveryRecord]] = {}
        construction_owners: dict[str, str] = {}
        for d in delivery_records:
            if not isinstance(d, DeliveryRecord):
                raise TypeError("delivery_records must contain DeliveryRecord instances")
            if d.source != expected_source:
                raise ExecutionModeError(
                    f"delivery {d.project_id!r} source {d.source!r} does not match {expected_source!r}"
                )
            if d.project_id in delivery_map:
                raise DeliveryContractError(f"duplicate project_id {d.project_id!r}")
            linked_handover = handover_map.get(d.handover_id)
            if linked_handover is not None and linked_handover.crm_customer_id != d.crm_customer_id:
                raise DeliveryContractError(
                    f"delivery {d.project_id!r} crm_customer_id {d.crm_customer_id!r} conflicts with "
                    f"handover {d.handover_id!r} customer {linked_handover.crm_customer_id!r}"
                )
            for c_tid in d.construction_ticket_refs:
                if c_tid in construction_owners and construction_owners[c_tid] != d.crm_customer_id:
                    raise DeliveryContractError(
                        f"construction ticket {c_tid!r} assigned to conflicting customers"
                    )
                construction_owners[c_tid] = d.crm_customer_id
            delivery_map[d.project_id] = d
            by_customer_deliveries.setdefault(d.crm_customer_id, []).append(d)

        contexts: dict[str, CustomerMaintenanceContext] = {}
        all_cids = set(known_customer_ids) | set(by_customer_handovers) | set(by_customer_deliveries)
        for cid in sorted(all_cids):
            c_deliveries = by_customer_deliveries.get(cid, [])
            c_handovers = by_customer_handovers.get(cid, [])
            if not c_deliveries and not c_handovers:
                continue
            contexts[cid] = _evaluate_customer_context(
                cid,
                c_handovers,
                c_deliveries,
                handover_map,
                assessments,
                as_of=as_of,
                normalize_iso_timestamps=normalize_iso_timestamps,
                timestamp_tz=timestamp_tz,
            )

        return cls(
            mode=mode,
            handovers=MappingProxyType(handover_map),
            deliveries=MappingProxyType(delivery_map),
            handover_assessments=MappingProxyType(assessments),
            customer_contexts=MappingProxyType(contexts),
            construction_ticket_owners=MappingProxyType(construction_owners),
        )


def parse_handover_record(
    payload: Any,
    *,
    mode: ExecutionMode = ExecutionMode.SYNTHETIC_OFFLINE,
) -> HandoverRecord:
    """Validate a C-HANDOVER-001 payload into an immutable HandoverRecord."""
    doc = _require_contract_dict(payload, "C-HANDOVER-001 handover", mode=mode)
    hid = _required_str(doc, "handover_id", "C-HANDOVER-001", HandoverContractError)
    cid = _required_str(doc, "crm_customer_id", "C-HANDOVER-001", HandoverContractError)
    cref = _required_str(doc, "contract_ref", "C-HANDOVER-001", HandoverContractError)
    cstatus = _required_str(doc, "contract_status", "C-HANDOVER-001", HandoverContractError)
    from_role = _required_str(doc, "from_role", "C-HANDOVER-001", HandoverContractError)
    to_role = _required_str(doc, "to_role", "C-HANDOVER-001", HandoverContractError)
    if from_role != "Sales Agent" or to_role != "Project Agent":
        raise HandoverContractError(
            "C-HANDOVER-001 requires anonymized role handoff 'Sales Agent' -> 'Project Agent'"
        )
    signed_on = _optional_str(doc, "signed_on", "C-HANDOVER-001", HandoverContractError, strip_blank=False)
    scope_ref = _optional_str(doc, "scope_summary_ref", "C-HANDOVER-001", HandoverContractError)
    maint_clause = doc.get("maintenance_clause_present")
    if maint_clause is not None and type(maint_clause) is not bool:
        raise HandoverContractError("C-HANDOVER-001 maintenance_clause_present must be bool or null")
    source = (
        SOURCE_SYNTHETIC_FIXTURE
        if mode is ExecutionMode.SYNTHETIC_OFFLINE
        else SOURCE_READONLY_VERIFIED
    )
    return HandoverRecord(
        handover_id=hid,
        crm_customer_id=cid,
        contract_ref=cref,
        contract_status=cstatus,
        signed_on=signed_on,
        from_role=from_role,
        to_role=to_role,
        scope_summary_ref=scope_ref,
        maintenance_clause_present=maint_clause,
        source=source,
    )


def assess_handover_for_delivery(
    record: HandoverRecord,
    *,
    known_customer_ids: set[str] | frozenset[str],
    as_of: date,
    normalize_iso_timestamps: bool = False,
    timestamp_tz: tzinfo | None = None,
) -> HandoverAssessment:
    """Evaluate fail-closed D2->D3 project initiation eligibility."""
    if not isinstance(record, HandoverRecord):
        raise TypeError("record must be a HandoverRecord")
    if type(as_of) is not date:
        raise TypeError("as_of must be a datetime.date instance")

    reasons: list[str] = []
    warnings: list[str] = []
    if record.crm_customer_id not in known_customer_ids:
        reasons.append(f"交接单 {record.handover_id} 客户 {record.crm_customer_id} 不在已核验客户清单内")
    if record.contract_status != "signed":
        reasons.append(f"交接单 {record.handover_id} 合同状态为 {record.contract_status!r}（非 signed），禁止自动立项")
    if record.signed_on is not None:
        signed_date = parse_controlled_date(
            record.signed_on,
            normalize_iso_timestamps=normalize_iso_timestamps,
            timestamp_tz=timestamp_tz,
        )
        if signed_date is None:
            reasons.append(f"交接单 {record.handover_id} 签约日期格式无效")
        elif signed_date > as_of:
            reasons.append(f"交接单 {record.handover_id} 签约日期位于未来")

    if record.scope_summary_ref is None:
        warnings.append("交付范围待人工确认")
    if record.maintenance_clause_present is None:
        warnings.append("维保条款状态未提供")

    eligible = len(reasons) == 0
    return HandoverAssessment(
        handover_id=record.handover_id,
        crm_customer_id=record.crm_customer_id,
        eligible_for_delivery=eligible,
        status="APPROVED_FOR_DELIVERY" if eligible else "MANUAL_REVIEW",
        reasons=tuple(reasons),
        warnings=tuple(warnings),
    )


def parse_delivery_record(
    payload: Any,
    *,
    mode: ExecutionMode = ExecutionMode.SYNTHETIC_OFFLINE,
) -> DeliveryRecord:
    """Validate a C-DELIVERY-001 payload into an immutable DeliveryRecord."""
    doc = _require_contract_dict(payload, "C-DELIVERY-001 delivery", mode=mode)
    pid = _required_str(doc, "project_id", "C-DELIVERY-001", DeliveryContractError)
    hid = _required_str(doc, "handover_id", "C-DELIVERY-001", DeliveryContractError)
    cid = _required_str(doc, "crm_customer_id", "C-DELIVERY-001", DeliveryContractError)
    stage = _required_str(doc, "delivery_stage", "C-DELIVERY-001", DeliveryContractError)

    raw_refs = doc.get("construction_ticket_refs")
    if raw_refs is None:
        c_refs: tuple[str, ...] = ()
    else:
        if not isinstance(raw_refs, (list, tuple)):
            raise DeliveryContractError("C-DELIVERY-001 construction_ticket_refs must be a list of strings")
        parsed_refs: list[str] = []
        for idx, item in enumerate(raw_refs):
            if not isinstance(item, str) or not item.strip():
                raise DeliveryContractError(
                    f"C-DELIVERY-001 construction_ticket_refs[{idx}] must be a non-empty string"
                )
            parsed_refs.append(item.strip())
        c_refs = tuple(dict.fromkeys(parsed_refs))

    acc_ref = _optional_str(doc, "acceptance_ref", "C-DELIVERY-001", DeliveryContractError)
    accepted_on = _optional_str(doc, "accepted_on", "C-DELIVERY-001", DeliveryContractError, strip_blank=False)
    m_start = _optional_str(doc, "maintenance_start_on", "C-DELIVERY-001", DeliveryContractError, strip_blank=False)
    m_end = _optional_str(doc, "maintenance_end_on", "C-DELIVERY-001", DeliveryContractError, strip_blank=False)
    archive_ref = _optional_str(doc, "archive_handoff_ref", "C-DELIVERY-001", DeliveryContractError)
    source = (
        SOURCE_SYNTHETIC_FIXTURE
        if mode is ExecutionMode.SYNTHETIC_OFFLINE
        else SOURCE_READONLY_VERIFIED
    )
    return DeliveryRecord(
        project_id=pid,
        handover_id=hid,
        crm_customer_id=cid,
        delivery_stage=stage,
        construction_ticket_refs=c_refs,
        acceptance_ref=acc_ref,
        accepted_on=accepted_on,
        maintenance_start_on=m_start,
        maintenance_end_on=m_end,
        archive_handoff_ref=archive_ref,
        source=source,
    )


def _evaluate_customer_context(
    cid: str,
    c_handovers: Sequence[HandoverRecord],
    c_deliveries: Sequence[DeliveryRecord],
    handover_map: Mapping[str, HandoverRecord],
    assessments: Mapping[str, HandoverAssessment],
    *,
    as_of: date,
    normalize_iso_timestamps: bool,
    timestamp_tz: tzinfo | None,
) -> CustomerMaintenanceContext:
    issues: list[str] = []
    warnings: list[str] = []

    if not c_deliveries:
        for h in c_handovers:
            assessment = assessments[h.handover_id]
            if not assessment.eligible_for_delivery:
                issues.extend(assessment.reasons)
            else:
                issues.append(f"交接单 {h.handover_id} 尚未录入项目交付验收记录")
        return CustomerMaintenanceContext(
            crm_customer_id=cid,
            window_status="UNVERIFIED",
            service_note="维保合同有效性未提供",
            review_issues=tuple(dict.fromkeys(issues)),
            warnings=tuple(dict.fromkeys(warnings)),
        )

    active_windows: list[tuple[date, date]] = []
    expired_windows: list[date] = []
    future_windows: list[date] = []

    for d in c_deliveries:
        if d.archive_handoff_ref in (None, "UNKNOWN"):
            warnings.append(f"项目 {d.project_id} 待归档总结")
        linked = handover_map.get(d.handover_id)
        if linked is None:
            issues.append(f"项目 {d.project_id} 缺少关联签约交接单 {d.handover_id}")
            continue
        h_assess = assessments[d.handover_id]
        if not h_assess.eligible_for_delivery:
            issues.extend(h_assess.reasons)
            continue
        if linked.maintenance_clause_present is False:
            issues.append(f"交接单 {linked.handover_id} 明确不含维保条款，需人工确认售后性质")
            continue
        if d.delivery_stage not in CANONICAL_DELIVERY_STAGES:
            issues.append(f"项目 {d.project_id} 交付阶段 {d.delivery_stage!r} 未知，待人工核实")
            continue
        if d.delivery_stage != "accepted":
            issues.append(f"项目 {d.project_id} 处于交付阶段 {d.delivery_stage}（未验收），不自动转入正式维保")
            continue
        if d.acceptance_ref is None:
            issues.append(f"项目 {d.project_id} 已标验收但缺失验收单编号，待人工核实")
            continue
        if d.accepted_on is not None:
            acc_date = parse_controlled_date(
                d.accepted_on,
                normalize_iso_timestamps=normalize_iso_timestamps,
                timestamp_tz=timestamp_tz,
            )
            if acc_date is None or acc_date > as_of:
                issues.append(f"项目 {d.project_id} 验收日期无效或晚于基准日")
                continue

        start_d = parse_controlled_date(
            d.maintenance_start_on,
            normalize_iso_timestamps=normalize_iso_timestamps,
            timestamp_tz=timestamp_tz,
        )
        end_d = parse_controlled_date(
            d.maintenance_end_on,
            normalize_iso_timestamps=normalize_iso_timestamps,
            timestamp_tz=timestamp_tz,
        )
        if start_d is None or end_d is None or end_d < start_d:
            issues.append(f"项目 {d.project_id} 维保有效期缺失或起止格式无效，待人工核实")
            continue

        if start_d <= as_of <= end_d:
            active_windows.append((start_d, end_d))
        elif as_of > end_d:
            expired_windows.append(end_d)
            issues.append(f"项目 {d.project_id} 维保期已届满（止于 {end_d.isoformat()}），续保状态待人工核实")
        else:
            future_windows.append(start_d)
            issues.append(f"项目 {d.project_id} 维保期尚未生效（始于 {start_d.isoformat()}），待人工核实")

    if issues:
        status = (
            "EXPIRED"
            if expired_windows and not active_windows
            else ("NOT_STARTED" if future_windows and not active_windows else "UNVERIFIED")
        )
        note = (
            f"维保期已届满（止于 {max(expired_windows).isoformat()}）"
            if status == "EXPIRED"
            else (
                f"维保期尚未生效（始于 {min(future_windows).isoformat()}）"
                if status == "NOT_STARTED"
                else "维保合同有效性未提供"
            )
        )
        return CustomerMaintenanceContext(
            crm_customer_id=cid,
            window_status=status,
            service_note=note,
            review_issues=tuple(dict.fromkeys(issues)),
            warnings=tuple(dict.fromkeys(warnings)),
        )

    earliest = min(s for s, _ in active_windows)
    latest = max(e for _, e in active_windows)
    return CustomerMaintenanceContext(
        crm_customer_id=cid,
        window_status="ACTIVE",
        service_note=f"已核验验收且处于维保期内（{earliest.isoformat()}~{latest.isoformat()}）",
        review_issues=(),
        warnings=tuple(dict.fromkeys(warnings)),
    )
