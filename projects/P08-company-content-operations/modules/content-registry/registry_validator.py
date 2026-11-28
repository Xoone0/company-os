"""Offline 5-stage gate validator for P08 Company Content Operations (D5 domain).

Enforces strict `COMPANY`-only domain boundaries, version traceability, material
license breakdown, and fail-closed Stage 4 pre-release gates defined in
`projects/P08-company-content-operations/docs/CONTENT_ASSET_REGISTRY_TEMPLATE.md`.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
import re
from typing import Any

SYNTHETIC_MARKER = "COMPANY_OS_SYNTHETIC_ONLY_V0"
ALLOWED_DESENSITIZATION = frozenset({"SYNTHETIC_ONLY", "DESENSITIZED_VERIFIED", "UNVERIFIED"})
ALLOWED_LICENSE_STATUS = frozenset({"ALL_CLEARED", "SYNTHETIC_DEMO_ONLY", "UNVERIFIED"})
ALLOWED_MATERIAL_LICENSES = frozenset({"CLEARED", "SYNTHETIC_DEMO_ONLY", "UNVERIFIED", "UNKNOWN"})
ALLOWED_REVIEW_DECISIONS = frozenset({"APPROVED_INTERNAL", "APPROVED_PUBLIC", "HOLD_FOR_REVIEW"})
ALLOWED_PUBLISH_STATES = frozenset({"NOT_PUBLISHED", "BLOCKED_PENDING_RIGHTS_REVIEW", "PUBLISHED"})

REQUIRED_CARD_FIELDS = (
    "asset_registry_id",
    "topic_title",
    "target_audience",
    "content_owner",
    "topic_source",
    "slides_artifact_ref",
    "case_desensitization",
    "script_artifact_ref",
    "planned_channels",
    "schedule_window",
    "license_status",
    "pre_release_reviewer",
    "review_decision",
    "external_publish_state",
    "current_version",
    "archive_index_ref",
)

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class ContentRegistryContractError(ValueError):
    """Structural, domain, or traceability contract error in a P08 content registry card."""


class ContentReleaseGateError(ContentRegistryContractError):
    """Stage 4 fail-closed release gate violation (attempted release with unverified rights)."""


def _req_str(obj: Mapping[str, Any], key: str, label: str) -> str:
    val = obj.get(key)
    if not isinstance(val, str) or not val.strip():
        raise ContentRegistryContractError(f"{label}: required field {key!r} must be a non-empty string")
    return val.strip()


def _is_unknown(val: str) -> bool:
    upper = val.strip().upper()
    return upper in {"UNKNOWN", "UNVERIFIED"} or upper.startswith("UNKNOWN") or "UNKNOWN" in upper


@dataclass(frozen=True)
class ContentRegistryAudit:
    """Immutable audit verdict for a P08 5-stage content asset registry entry."""

    asset_registry_id: str
    current_version: str
    synthetic_only: bool
    review_decision: str
    external_publish_state: str
    can_publish_externally: bool
    archive_ready: bool
    blocking_reasons: tuple[str, ...]


def validate_and_audit_registry(
    payload: Any,
    *,
    synthetic_only: bool = True,
) -> ContentRegistryAudit:
    """Validate all 5 stages of a P08 content registry card and enforce release gates."""
    if not isinstance(payload, Mapping):
        raise ContentRegistryContractError("registry card must be a mapping object")

    domain = payload.get("domain")
    if domain != "COMPANY":
        raise ContentRegistryContractError(
            f"P08 content asset must strictly belong to 'COMPANY' domain, got {domain!r}"
        )

    marker = payload.get("data_marker")
    if synthetic_only:
        if marker != SYNTHETIC_MARKER:
            raise ContentRegistryContractError(
                f"offline synthetic mode requires data_marker={SYNTHETIC_MARKER!r}"
            )
    else:
        if marker == SYNTHETIC_MARKER:
            raise ContentRegistryContractError(
                "verified content mode refuses synthetic-marked registry payload"
            )

    fields = {k: _req_str(payload, k, "registry card") for k in REQUIRED_CARD_FIELDS}

    if fields["case_desensitization"] not in ALLOWED_DESENSITIZATION:
        raise ContentRegistryContractError(
            f"invalid case_desensitization {fields['case_desensitization']!r}"
        )
    if fields["license_status"] not in ALLOWED_LICENSE_STATUS:
        raise ContentRegistryContractError(f"invalid license_status {fields['license_status']!r}")
    if fields["review_decision"] not in ALLOWED_REVIEW_DECISIONS:
        raise ContentRegistryContractError(f"invalid review_decision {fields['review_decision']!r}")
    if fields["external_publish_state"] not in ALLOWED_PUBLISH_STATES:
        raise ContentRegistryContractError(
            f"invalid external_publish_state {fields['external_publish_state']!r}"
        )

    # Validate Stage 5 version history traceability
    history = payload.get("version_history")
    if not isinstance(history, list) or not history:
        raise ContentRegistryContractError("version_history must be a non-empty list")
    seen_versions: set[str] = set()
    last_version = ""
    for idx, entry in enumerate(history):
        if not isinstance(entry, Mapping):
            raise ContentRegistryContractError(f"version_history[{idx}] must be an object")
        ver = _req_str(entry, "version", f"version_history[{idx}]")
        vdate = _req_str(entry, "date", f"version_history[{idx}]")
        if not _DATE_RE.match(vdate):
            raise ContentRegistryContractError(f"version_history[{idx}] date must be YYYY-MM-DD")
        try:
            date.fromisoformat(vdate)
        except ValueError as exc:
            raise ContentRegistryContractError(f"version_history[{idx}] invalid calendar date") from exc
        for req_k in ("actor_role", "stage", "input_ref", "output_ref", "summary"):
            _req_str(entry, req_k, f"version_history[{idx}]")
        if ver in seen_versions:
            raise ContentRegistryContractError(f"duplicate version {ver!r} in version_history")
        seen_versions.add(ver)
        last_version = ver

    if last_version != fields["current_version"]:
        raise ContentRegistryContractError(
            f"current_version {fields['current_version']!r} must match latest version_history entry {last_version!r}"
        )

    # Validate material license breakdown
    materials = payload.get("materials")
    if not isinstance(materials, list) or not materials:
        raise ContentRegistryContractError("materials must be a non-empty list")
    seen_mats: set[str] = set()
    unverified_materials: list[str] = []
    for idx, mat in enumerate(materials):
        if not isinstance(mat, Mapping):
            raise ContentRegistryContractError(f"materials[{idx}] must be an object")
        mid = _req_str(mat, "material_id", f"materials[{idx}]")
        if mid in seen_mats:
            raise ContentRegistryContractError(f"duplicate material_id {mid!r}")
        seen_mats.add(mid)
        for req_k in ("material_type", "stage", "source_note"):
            _req_str(mat, req_k, f"materials[{idx}]")
        m_lic = _req_str(mat, "license_status", f"materials[{idx}]")
        if m_lic not in ALLOWED_MATERIAL_LICENSES:
            raise ContentRegistryContractError(f"materials[{idx}] invalid license_status {m_lic!r}")
        ext_ok = mat.get("external_publish_allowed")
        if type(ext_ok) is not bool:
            raise ContentRegistryContractError(
                f"materials[{idx}] external_publish_allowed must be a boolean"
            )
        if m_lic != "CLEARED":
            unverified_materials.append(mid)
            if ext_ok:
                raise ContentReleaseGateError(
                    f"material {mid!r} with license_status={m_lic!r} cannot allow external publishing"
                )

    if fields["license_status"] == "ALL_CLEARED" and unverified_materials:
        raise ContentReleaseGateError(
            f"card claims ALL_CLEARED but materials {unverified_materials} are not CLEARED"
        )

    # Stage 4 Fail-Closed Release Gate
    blocking: list[str] = []
    if synthetic_only or marker == SYNTHETIC_MARKER:
        blocking.append("合成演示资产（COMPANY_OS_SYNTHETIC_ONLY_V0）禁止对外发布")
    if _is_unknown(fields["content_owner"]):
        blocking.append("content_owner 为 UNKNOWN/UNVERIFIED")
    if _is_unknown(fields["pre_release_reviewer"]):
        blocking.append("pre_release_reviewer 为 UNKNOWN/UNVERIFIED")
    if _is_unknown(fields["planned_channels"]):
        blocking.append("planned_channels 为 UNKNOWN/UNVERIFIED")
    if fields["case_desensitization"] != "DESENSITIZED_VERIFIED":
        blocking.append(f"案例脱敏状态为 {fields['case_desensitization']}（非 DESENSITIZED_VERIFIED）")
    if fields["license_status"] != "ALL_CLEARED":
        blocking.append(f"整体素材许可状态为 {fields['license_status']}（非 ALL_CLEARED）")
    if unverified_materials:
        blocking.append("存在未清权素材：" + ",".join(unverified_materials))

    must_hold_review = (
        _is_unknown(fields["content_owner"])
        or _is_unknown(fields["pre_release_reviewer"])
        or fields["license_status"] != "ALL_CLEARED"
        or bool(unverified_materials)
    )
    if must_hold_review and fields["review_decision"] != "HOLD_FOR_REVIEW":
        raise ContentReleaseGateError(
            f"Stage 4 gate requires review_decision='HOLD_FOR_REVIEW' when owner/reviewer/license is unverified, got {fields['review_decision']!r}"
        )
    if blocking:
        if fields["review_decision"] == "APPROVED_PUBLIC":
            raise ContentReleaseGateError(
                f"cannot mark APPROVED_PUBLIC while blocking conditions exist: {blocking}"
            )
        if fields["external_publish_state"] == "PUBLISHED":
            raise ContentReleaseGateError(
                f"cannot mark PUBLISHED while blocking conditions exist: {blocking}"
            )

    can_publish = (
        not blocking
        and fields["review_decision"] == "APPROVED_PUBLIC"
        and fields["external_publish_state"] in {"NOT_PUBLISHED", "PUBLISHED"}
    )
    archive_ready = not _is_unknown(fields["archive_index_ref"])

    return ContentRegistryAudit(
        asset_registry_id=fields["asset_registry_id"],
        current_version=fields["current_version"],
        synthetic_only=synthetic_only,
        review_decision=fields["review_decision"],
        external_publish_state=fields["external_publish_state"],
        can_publish_externally=can_publish,
        archive_ready=archive_ready,
        blocking_reasons=tuple(blocking),
    )
