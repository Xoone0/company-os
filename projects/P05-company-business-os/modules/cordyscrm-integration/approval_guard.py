"""Offline CRM approval payload-integrity & create-deduplication guard.

Modeled directly on the FNOS field incident (2026-11-28):
1. Two CRM approval requests were rejected because submitted data drifted from
   approved data (never execute silently on mismatch).
2. Re-approving an update with matching submitted/approved payloads succeeds.
3. On customer creation review, if exactly one existing customer record matches
   the exact normalized name, reuse that existing record instead of creating a
   duplicate; if multiple existing records share the name, fail closed to manual
   review (never guess).
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from adapters.crm_adapter import CustomerPage, CustomerSummary

ALLOWED_APPROVAL_ACTIONS = frozenset({"create", "update"})


class ApprovalIntegrityError(ValueError):
    """Structural error in approval verification inputs."""


@dataclass(frozen=True)
class ApprovalCheckResult:
    """Deterministic verdict for a single CRM approval execution check."""

    action: str
    decision: str  # "EXECUTE" | "REUSE_EXISTING" | "REJECT_MISMATCH" | "MANUAL_REVIEW_AMBIGUOUS"
    target_customer_id: str | None
    matched_existing_id: str | None
    mismatched_fields: tuple[str, ...]
    reason: str


def _normalize_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned if cleaned else None
    if isinstance(value, Mapping):
        return {k: _normalize_value(v) for k, v in sorted(value.items())}
    if isinstance(value, list):
        return [_normalize_value(v) for v in value]
    return value


def _normalize_payload(payload: Any, label: str) -> dict[str, Any]:
    if not isinstance(payload, Mapping):
        raise ApprovalIntegrityError(f"{label} must be a mapping object")
    out: dict[str, Any] = {}
    for k, v in payload.items():
        if not isinstance(k, str) or not k.strip():
            raise ApprovalIntegrityError(f"{label} field names must be non-empty strings")
        if k.startswith("_"):
            continue
        out[k.strip()] = _normalize_value(v)
    return out


def _extract_existing(
    existing_customers: CustomerPage | Sequence[CustomerSummary] | None,
) -> tuple[CustomerSummary, ...]:
    if existing_customers is None:
        return ()
    if isinstance(existing_customers, CustomerPage):
        items: Sequence[Any] = existing_customers.items
    elif isinstance(existing_customers, (list, tuple)):
        items = existing_customers
    else:
        raise ApprovalIntegrityError("existing_customers must be CustomerPage, list/tuple of CustomerSummary, or None")
    out: list[CustomerSummary] = []
    for idx, item in enumerate(items):
        if not isinstance(item, CustomerSummary):
            raise ApprovalIntegrityError(f"existing_customers[{idx}] must be a CustomerSummary")
        out.append(item)
    return tuple(out)


def verify_approval_before_execution(
    submitted_payload: Mapping[str, Any],
    approved_payload: Mapping[str, Any],
    *,
    action: str,
    target_customer_id: str | None = None,
    existing_customers: CustomerPage | Sequence[CustomerSummary] | None = None,
) -> ApprovalCheckResult:
    """Verify submitted vs. approved CRM write payloads and prevent duplicate customer creation."""
    if action not in ALLOWED_APPROVAL_ACTIONS:
        raise ApprovalIntegrityError(f"unsupported approval action {action!r}")

    submitted = _normalize_payload(submitted_payload, "submitted_payload")
    approved = _normalize_payload(approved_payload, "approved_payload")
    existing = _extract_existing(existing_customers)

    clean_target: str | None = None
    if target_customer_id is not None:
        if not isinstance(target_customer_id, str) or not target_customer_id.strip():
            raise ApprovalIntegrityError("target_customer_id must be a non-empty string when provided")
        clean_target = target_customer_id.strip()

    if action == "update" and clean_target is None:
        raise ApprovalIntegrityError("update approval check requires explicit target_customer_id")

    all_keys = sorted(set(submitted.keys()) | set(approved.keys()))
    mismatched = tuple(k for k in all_keys if submitted.get(k) != approved.get(k))
    if mismatched:
        return ApprovalCheckResult(
            action=action,
            decision="REJECT_MISMATCH",
            target_customer_id=clean_target,
            matched_existing_id=None,
            mismatched_fields=mismatched,
            reason=f"提交数据与获批数据不一致，拒绝执行（差异字段：{','.join(mismatched)}）",
        )

    if action == "update":
        payload_id = approved.get("id")
        if payload_id is not None and payload_id != clean_target:
            return ApprovalCheckResult(
                action=action,
                decision="REJECT_MISMATCH",
                target_customer_id=clean_target,
                matched_existing_id=None,
                mismatched_fields=("id",),
                reason=f"更新目标客户标识 {clean_target!r} 与获批载荷 id {payload_id!r} 不一致，拒绝执行",
            )
        return ApprovalCheckResult(
            action=action,
            decision="EXECUTE",
            target_customer_id=clean_target,
            matched_existing_id=clean_target,
            mismatched_fields=(),
            reason="提交数据、目标客户与获批数据完全一致，允许执行更新",
        )

    # action == "create": check exact normalized customer name against existing CRM records
    approved_name = approved.get("name")
    if not isinstance(approved_name, str) or not approved_name.strip():
        return ApprovalCheckResult(
            action=action,
            decision="MANUAL_REVIEW_AMBIGUOUS",
            target_customer_id=None,
            matched_existing_id=None,
            mismatched_fields=(),
            reason="新建客户缺少有效客户名称，转人工核实",
        )

    exact_matches = [
        c.id
        for c in existing
        if isinstance(c.name, str) and c.name.strip() == approved_name
    ]
    if len(exact_matches) == 1:
        return ApprovalCheckResult(
            action=action,
            decision="REUSE_EXISTING",
            target_customer_id=None,
            matched_existing_id=exact_matches[0],
            mismatched_fields=(),
            reason=f"同名客户已存在唯一记录 {exact_matches[0]}，沿用现有记录避免重复建客",
        )
    if len(exact_matches) > 1:
        return ApprovalCheckResult(
            action=action,
            decision="MANUAL_REVIEW_AMBIGUOUS",
            target_customer_id=None,
            matched_existing_id=None,
            mismatched_fields=(),
            reason=f"存在 {len(exact_matches)} 条同名客户记录，无法唯一确定复用目标，转人工核实",
        )

    return ApprovalCheckResult(
        action=action,
        decision="EXECUTE",
        target_customer_id=None,
        matched_existing_id=None,
        mismatched_fields=(),
        reason="提交数据与获批数据一致且无重名存量记录，允许新建客户",
    )


def batch_verify_approvals(
    requests: Sequence[Mapping[str, Any]],
    *,
    existing_customers: CustomerPage | Sequence[CustomerSummary] | None = None,
) -> tuple[ApprovalCheckResult, ...]:
    """Verify a batch of CRM approval items deterministically without mutating inputs."""
    if not isinstance(requests, (list, tuple)):
        raise ApprovalIntegrityError("requests must be a list or tuple")
    results: list[ApprovalCheckResult] = []
    for idx, req in enumerate(requests):
        if not isinstance(req, Mapping):
            raise ApprovalIntegrityError(f"approval batch item {idx} must be a mapping")
        for required_key in ("action", "submitted", "approved"):
            if required_key not in req:
                raise ApprovalIntegrityError(f"approval batch item {idx} missing {required_key!r}")
        results.append(
            verify_approval_before_execution(
                req["submitted"],
                req["approved"],
                action=req["action"],
                target_customer_id=req.get("target_customer_id"),
                existing_customers=existing_customers,
            )
        )
    return tuple(results)
