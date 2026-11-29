"""Track 1A candidate: offline deliverable-registration entry point (`C-DELIVERABLE-001`).

Minimal, fail-closed contract for the dedicated Hermes workflow-MCP "deliverable
registration" entry point proposed in `docs/FNOS_REMEDIATION_PLAN.md` Track 1A.
Field verification on FNOS confirmed that the existing live tool `wf_deliverable_add`
accepts both `status=ready` and `status=waived`; allowing it directly would expose
waivers before `DEC-03`. Track 1A therefore requires a dedicated ready-only entry point
where the server fixes `status="ready"` and authorizes against the server-verified
caller identity (never a self-asserted payload role).

This module is a **synthetic-only reference implementation** with no transport and no
writes to the workflow service, CordysCRM, OTOBO or any notification channel.

Guardrails:
- Only `ExecutionMode.SYNTHETIC_OFFLINE` is accepted; non-synthetic ledgers,
  non-synthetic catalogs and `RolePolicy(confirmed=True)` are all refused before `DEC-06`.
- Role gate is injected via `RolePolicy`, **deny-all by default**, and evaluated solely
  against the server-verified `verified_caller_role`.
- Client-supplied `status` is rejected (`status="waived"` -> `WAIVER_PENDING_DEC_03`,
  any other `status` -> `STATUS_SERVER_FIXED`); accepted entries are fixed to `"ready"`.
- Any `waiver*` field is rejected outright (`WAIVER_PENDING_DEC_03`); controlled waivers
  remain plan-only until `DEC-03`.
- All regex field validators use `fullmatch()` so trailing newlines cannot bypass format
  checks or split deduplication keys.
- Every attempt (accepted, duplicate or rejected) is appended to an in-memory SHA-256
  hash-chained audit log holding desensitized fields only (never the free-text note).
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from datetime import date
import hashlib
import json
import re
from types import MappingProxyType
from typing import Any

from adapters.crm_adapter import SYNTHETIC_MARKER
from handover_delivery_service import CANONICAL_DELIVERY_STAGES, DeliveryLedger
from maintenance_service import ExecutionMode, ExecutionModeError, parse_controlled_date

CONTRACT_ID = "C-DELIVERABLE-001"
CONTRACT_VERSION = "v0.1-candidate"
# Verified live FNOS tool accepts both status=ready and status=waived; DO NOT allowlist directly.
LIVE_EXISTING_TOOL_DO_NOT_ALLOWLIST = "wf_deliverable_add"
# Dedicated server-fixed ready-only registration tool name still pending implementation/confirmation.
TOOL_NAME_PLACEHOLDER = "PENDING_DEDICATED_READY_ONLY_TOOL_NAME"
FIXED_STATUS = "ready"

CANONICAL_ROLES = frozenset({"Sales Agent", "Project Agent", "Technical Agent"})

DECISION_ACCEPTED = "ACCEPTED"
DECISION_DUPLICATE = "DUPLICATE"
DECISION_REJECTED = "REJECTED"

GENESIS_HASH = "0" * 64

REQUIRED_FIELDS = (
    "request_id",
    "project_id",
    "delivery_stage",
    "deliverable_type",
    "artifact_ref",
    "artifact_sha256",
    "submitted_on",
)
OPTIONAL_FIELDS = ("submitted_by_role", "note")
_CONTROL_FIELDS = ("_fixture_marker",)
ALLOWED_FIELDS = frozenset(REQUIRED_FIELDS + OPTIONAL_FIELDS + _CONTROL_FIELDS)

NOTE_MAX_LEN = 200

# All field patterns are evaluated with fullmatch() so trailing newlines are strictly rejected.
_REQUEST_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{7,63}")
_TOKEN_RE = re.compile(r"[a-z][a-z0-9_]{1,63}")
_SHA256_RE = re.compile(r"[0-9a-f]{64}")
# Controlled logical namespace (no dots/IPs) followed by 1..7 non-dot path segments.
_ARTIFACT_REF_RE = re.compile(r"synthetic://[a-z][a-z0-9_-]{0,31}(?:/[A-Za-z0-9][A-Za-z0-9._-]{0,63}){1,7}")
_IPV4_RE = re.compile(r"(?:^|[^0-9])\d{1,3}(?:\.\d{1,3}){3}(?:$|[^0-9])")
_EMAIL_RE = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")
_URL_RE = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://")
_LONG_DIGIT_RUN_RE = re.compile(r"\d(?:[\s().-]*\d){6,}")
_CTRL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")

REASON_MESSAGES = MappingProxyType({
    "PAYLOAD_NOT_MAPPING": "请求必须是映射对象",
    "SYNTHETIC_MARKER_MISSING": "离线模式仅接受带合成标记的请求",
    "WAIVER_PENDING_DEC_03": "豁免待 DEC-03：交付物登记入口禁止任何豁免字段或 status=waived",
    "STATUS_SERVER_FIXED": "status 由服务端固定为 ready，不接受客户端传入",
    "UNKNOWN_FIELD": "存在契约外字段",
    "MISSING_FIELD": "缺少必填字段",
    "INVALID_REQUEST_ID": "request_id 格式无效",
    "REQUEST_ID_CONFLICT": "request_id 已被不同内容的请求使用",
    "UNKNOWN_PROJECT": "项目不在交付台账中",
    "INVALID_STAGE": "delivery_stage 不在规范词表中",
    "STAGE_MISMATCH": "delivery_stage 与项目当前阶段不一致",
    "DELIVERABLE_TYPE_NOT_REQUIRED": "该阶段不要求此交付物类型",
    "INVALID_ARTIFACT_REF": "artifact_ref 必须是受控 synthetic:// 引用",
    "INVALID_ARTIFACT_SHA256": "artifact_sha256 必须是 64 位小写十六进制",
    "UNVERIFIED_CALLER_IDENTITY": "缺少或无效的服务端已验证调用者角色",
    "UNKNOWN_ROLE": "submitted_by_role 不是规范匿名角色",
    "CALLER_ROLE_MISMATCH": "submitted_by_role 与服务端已验证调用者角色不一致",
    "ROLE_DENIED": "角色策略未授权该登记（生产角色矩阵待 DEC-06）",
    "INVALID_SUBMITTED_ON": "submitted_on 必须是 YYYY-MM-DD",
    "SUBMITTED_ON_IN_FUTURE": "submitted_on 晚于基准日",
    "SUBMITTED_ON_BEFORE_PROJECT": "submitted_on 早于项目立项日",
    "INVALID_NOTE": "note 必须是不超过 200 字的单行字符串",
    "NOTE_CONTAINS_CONTACT_OR_URL": "note 不得包含邮箱、电话或链接",
})


class DeliverableRegistryError(ValueError):
    """Raised for structural misuse of the registry (not for rejected requests)."""


@dataclass(frozen=True)
class DeliverableRequirementCatalog:
    """Stage -> required deliverable types. Real workflow requirements are still `UNKNOWN`."""

    requirements: Mapping[str, frozenset[str]]
    source: str = "synthetic_fixture"

    @classmethod
    def from_fixture(cls, payload: Any) -> DeliverableRequirementCatalog:
        if not isinstance(payload, Mapping):
            raise DeliverableRegistryError("catalog fixture must be a synthetic-marked mapping")
        if "error" in payload or payload.get("status") in ("error", "ERROR", "failed"):
            raise DeliverableRegistryError("catalog fixture error envelope rejected")
        if payload.get("_fixture_marker") != SYNTHETIC_MARKER:
            raise DeliverableRegistryError("catalog fixture must be a synthetic-marked mapping")
        raw = payload.get("requirements")
        if not isinstance(raw, Mapping) or not raw:
            raise DeliverableRegistryError("catalog fixture requires a non-empty 'requirements' mapping")
        reqs: dict[str, frozenset[str]] = {}
        for stage, types in raw.items():
            if stage not in CANONICAL_DELIVERY_STAGES:
                raise DeliverableRegistryError(f"catalog stage {stage!r} is not canonical")
            if not isinstance(types, list) or not all(
                isinstance(t, str) and _TOKEN_RE.fullmatch(t) for t in types
            ):
                raise DeliverableRegistryError(f"catalog stage {stage!r} must list snake_case type tokens")
            if len(set(types)) != len(types):
                raise DeliverableRegistryError(f"catalog stage {stage!r} lists duplicate types")
            reqs[stage] = frozenset(types)
        return cls(requirements=MappingProxyType(reqs))

    def requires(self, stage: str, deliverable_type: str) -> bool:
        return deliverable_type in self.requirements.get(stage, frozenset())

    def known_type(self, deliverable_type: str) -> bool:
        return any(deliverable_type in types for types in self.requirements.values())


@dataclass(frozen=True)
class RolePolicy:
    """Injected role gate. Default instance denies everything (production matrix: `DEC-06`)."""

    grants: Mapping[str, frozenset[tuple[str, str]]] = field(
        default_factory=lambda: MappingProxyType({})
    )
    confirmed: bool = False
    decision_ref: str = "DEC-06"

    def __post_init__(self) -> None:
        if type(self.confirmed) is not bool:
            raise DeliverableRegistryError("policy confirmed flag must be a boolean")
        if not isinstance(self.grants, Mapping):
            raise DeliverableRegistryError("policy grants must be a mapping")
        for role, pairs in self.grants.items():
            if role not in CANONICAL_ROLES:
                raise DeliverableRegistryError(f"policy role {role!r} is not a canonical anonymized role")
            if not isinstance(pairs, (frozenset, set)):
                raise DeliverableRegistryError(f"policy grants for {role!r} must be a set of (stage, type) pairs")
            for pair in pairs:
                if (
                    not isinstance(pair, tuple)
                    or len(pair) != 2
                    or pair[0] not in CANONICAL_DELIVERY_STAGES
                    or not isinstance(pair[1], str)
                    or not _TOKEN_RE.fullmatch(pair[1])
                ):
                    raise DeliverableRegistryError(f"invalid policy grant pair {pair!r} for {role!r}")

    @classmethod
    def deny_all(cls) -> RolePolicy:
        return cls()

    @classmethod
    def synthetic_candidate(
        cls, grants: Mapping[str, list[tuple[str, str]] | set[tuple[str, str]]]
    ) -> RolePolicy:
        """Build an explicitly **unconfirmed** policy for offline tests only."""
        frozen: dict[str, frozenset[tuple[str, str]]] = {}
        for role, pairs in grants.items():
            if role not in CANONICAL_ROLES:
                raise DeliverableRegistryError(f"policy role {role!r} is not a canonical anonymized role")
            frozen[role] = frozenset((str(s), str(t)) for s, t in pairs)
        return cls(grants=MappingProxyType(frozen), confirmed=False)

    def allows(self, role: str, stage: str, deliverable_type: str) -> bool:
        return (stage, deliverable_type) in self.grants.get(role, frozenset())


@dataclass(frozen=True)
class DeliverableEntry:
    entry_id: str
    request_id: str
    project_id: str
    delivery_stage: str
    deliverable_type: str
    artifact_ref: str
    artifact_sha256: str
    submitted_by_role: str
    submitted_on: str
    legacy_in_flight: bool
    status: str = FIXED_STATUS


@dataclass(frozen=True)
class RegistrationResult:
    decision: str
    reasons: tuple[str, ...]
    entry_id: str | None
    warnings: tuple[str, ...]
    audit_seq: int

    @property
    def messages(self) -> tuple[str, ...]:
        return tuple(REASON_MESSAGES[r] for r in self.reasons)


@dataclass(frozen=True)
class AuditEvent:
    """Desensitized, hash-chained audit record. Never contains note text or artifact content."""

    seq: int
    as_of: str
    contract_id: str
    decision: str
    reasons: tuple[str, ...]
    request_id: str | None
    project_id: str | None
    delivery_stage: str | None
    deliverable_type: str | None
    submitted_by_role: str | None
    artifact_sha256: str | None
    entry_id: str | None
    status: str | None
    legacy_in_flight: bool
    policy_confirmed: bool
    prev_hash: str
    event_hash: str


def _event_digest(fields: Mapping[str, Any]) -> str:
    canonical = json.dumps(fields, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _hashable_fields(event: AuditEvent) -> dict[str, Any]:
    data = asdict(event)
    data.pop("event_hash")
    data["reasons"] = list(event.reasons)
    return data


def verify_chain(events: tuple[AuditEvent, ...] | list[AuditEvent]) -> bool:
    """Return True only if seq numbering, prev_hash links and every event_hash are intact."""
    prev = GENESIS_HASH
    for idx, ev in enumerate(events):
        if not isinstance(ev, AuditEvent) or ev.seq != idx or ev.prev_hash != prev:
            return False
        if _event_digest(_hashable_fields(ev)) != ev.event_hash:
            return False
        prev = ev.event_hash
    return True


def _note_issue(note: Any) -> str | None:
    if not isinstance(note, str) or len(note) > NOTE_MAX_LEN or _CTRL_CHAR_RE.search(note):
        return "INVALID_NOTE"
    if _EMAIL_RE.search(note) or _URL_RE.search(note) or _LONG_DIGIT_RUN_RE.search(note):
        return "NOTE_CONTAINS_CONTACT_OR_URL"
    return None


def _is_valid_artifact_ref(ref: str) -> bool:
    if not _ARTIFACT_REF_RE.fullmatch(ref) or ".." in ref or _IPV4_RE.search(ref):
        return False
    segments = ref[len("synthetic://"):].split("/")
    return all(seg not in ("", ".", "..") for seg in segments)


def _canonical_request(doc: Mapping[str, Any], verified_caller_role: str | None) -> str:
    subset = {k: doc.get(k) for k in REQUIRED_FIELDS + OPTIONAL_FIELDS}
    subset["_verified_caller_role"] = verified_caller_role
    return json.dumps(subset, sort_keys=True, ensure_ascii=True, default=str)


class DeliverableRegistry:
    """Synthetic-only ready-only deliverable registration entry point with verified caller gate."""

    def __init__(
        self,
        ledger: DeliveryLedger,
        catalog: DeliverableRequirementCatalog,
        *,
        as_of: date,
        role_policy: RolePolicy | None = None,
        mode: ExecutionMode = ExecutionMode.SYNTHETIC_OFFLINE,
    ) -> None:
        if not isinstance(mode, ExecutionMode) or mode is not ExecutionMode.SYNTHETIC_OFFLINE:
            raise ExecutionModeError(
                f"{CONTRACT_ID}: mode {mode!r} refused; no production write path is authorized"
            )
        if not isinstance(ledger, DeliveryLedger) or ledger.mode is not ExecutionMode.SYNTHETIC_OFFLINE:
            raise ExecutionModeError(f"{CONTRACT_ID}: ledger must be a SYNTHETIC_OFFLINE DeliveryLedger")
        if not isinstance(catalog, DeliverableRequirementCatalog):
            raise TypeError("catalog must be a DeliverableRequirementCatalog")
        if catalog.source != "synthetic_fixture":
            raise ExecutionModeError(
                f"{CONTRACT_ID}: SYNTHETIC_OFFLINE refuses catalog with source {catalog.source!r}"
            )
        if type(as_of) is not date:
            raise TypeError("as_of must be a datetime.date instance")
        if role_policy is not None and not isinstance(role_policy, RolePolicy):
            raise TypeError("role_policy must be a RolePolicy or None")
        if role_policy is not None and role_policy.confirmed:
            raise ExecutionModeError(
                f"{CONTRACT_ID}: SYNTHETIC_OFFLINE refuses confirmed RolePolicy "
                f"(production role matrix pending {role_policy.decision_ref})"
            )
        self._ledger = ledger
        self._catalog = catalog
        self._as_of = as_of
        self._policy = role_policy if role_policy is not None else RolePolicy.deny_all()
        self._entries: dict[str, DeliverableEntry] = {}
        self._by_request: dict[str, tuple[str, str | None, str]] = {}
        self._by_dedupe: dict[tuple[str, str, str], str] = {}
        self._audit: list[AuditEvent] = []

    @property
    def entries(self) -> Mapping[str, DeliverableEntry]:
        return MappingProxyType(dict(self._entries))

    @property
    def audit_log(self) -> tuple[AuditEvent, ...]:
        return tuple(self._audit)

    def register(
        self,
        payload: Any,
        *,
        verified_caller_role: str | None = None,
    ) -> RegistrationResult:
        if not isinstance(payload, Mapping):
            return self._finish(DECISION_REJECTED, ("PAYLOAD_NOT_MAPPING",), {}, None, ())

        reasons: list[str] = []
        safe: dict[str, Any] = {}

        if payload.get("_fixture_marker") != SYNTHETIC_MARKER:
            reasons.append("SYNTHETIC_MARKER_MISSING")
        keys = [k for k in payload.keys()]
        if any(isinstance(k, str) and k.lower().startswith("waiver") for k in keys):
            reasons.append("WAIVER_PENDING_DEC_03")
        if "status" in payload:
            raw_status = payload.get("status")
            if isinstance(raw_status, str) and raw_status.strip().lower() == "waived":
                reasons.append("WAIVER_PENDING_DEC_03")
            else:
                reasons.append("STATUS_SERVER_FIXED")
        if any(
            not isinstance(k, str)
            or (
                k not in ALLOWED_FIELDS
                and k != "status"
                and not k.lower().startswith("waiver")
            )
            for k in keys
        ):
            reasons.append("UNKNOWN_FIELD")
        if any(
            not isinstance(payload.get(k), str) or not payload.get(k).strip()
            for k in REQUIRED_FIELDS
        ):
            reasons.append("MISSING_FIELD")

        if isinstance(verified_caller_role, str) and verified_caller_role in CANONICAL_ROLES:
            safe["submitted_by_role"] = verified_caller_role
        else:
            reasons.append("UNVERIFIED_CALLER_IDENTITY")

        if "submitted_by_role" in payload:
            claimed_role = payload.get("submitted_by_role")
            if not isinstance(claimed_role, str) or claimed_role not in CANONICAL_ROLES:
                reasons.append("UNKNOWN_ROLE")
            elif "submitted_by_role" in safe and claimed_role != safe["submitted_by_role"]:
                reasons.append("CALLER_ROLE_MISMATCH")

        request_id = payload.get("request_id")
        if isinstance(request_id, str) and request_id.strip():
            if _REQUEST_ID_RE.fullmatch(request_id):
                safe["request_id"] = request_id
            else:
                reasons.append("INVALID_REQUEST_ID")

        project = None
        project_id = payload.get("project_id")
        if isinstance(project_id, str) and project_id.strip():
            project = self._ledger.deliveries.get(project_id)
            if project is None:
                reasons.append("UNKNOWN_PROJECT")
            else:
                safe["project_id"] = project_id

        stage = payload.get("delivery_stage")
        if isinstance(stage, str) and stage.strip():
            if stage not in CANONICAL_DELIVERY_STAGES:
                reasons.append("INVALID_STAGE")
            else:
                safe["delivery_stage"] = stage
                if project is not None and project.delivery_stage != stage:
                    reasons.append("STAGE_MISMATCH")

        dtype = payload.get("deliverable_type")
        if isinstance(dtype, str) and dtype.strip():
            if self._catalog.known_type(dtype):
                safe["deliverable_type"] = dtype
            if "delivery_stage" in safe and not self._catalog.requires(safe["delivery_stage"], dtype):
                reasons.append("DELIVERABLE_TYPE_NOT_REQUIRED")
            elif "delivery_stage" not in safe and not self._catalog.known_type(dtype):
                reasons.append("DELIVERABLE_TYPE_NOT_REQUIRED")

        ref = payload.get("artifact_ref")
        if isinstance(ref, str) and ref.strip():
            if not _is_valid_artifact_ref(ref):
                reasons.append("INVALID_ARTIFACT_REF")

        sha = payload.get("artifact_sha256")
        if isinstance(sha, str) and sha.strip():
            if _SHA256_RE.fullmatch(sha):
                safe["artifact_sha256"] = sha
            else:
                reasons.append("INVALID_ARTIFACT_SHA256")

        submitted_on = payload.get("submitted_on")
        if isinstance(submitted_on, str) and submitted_on.strip():
            sub_d = parse_controlled_date(submitted_on)
            if sub_d is None:
                reasons.append("INVALID_SUBMITTED_ON")
            elif sub_d > self._as_of:
                reasons.append("SUBMITTED_ON_IN_FUTURE")
            elif project is not None and project.created_on is not None:
                created_d = parse_controlled_date(
                    project.created_on,
                    normalize_iso_timestamps=self._ledger.normalize_iso_timestamps,
                    timestamp_tz=self._ledger.timestamp_tz,
                )
                if created_d is not None and sub_d < created_d:
                    reasons.append("SUBMITTED_ON_BEFORE_PROJECT")

        if "note" in payload and payload.get("note") is not None:
            issue = _note_issue(payload.get("note"))
            if issue:
                reasons.append(issue)

        if (
            "submitted_by_role" in safe
            and "delivery_stage" in safe
            and "deliverable_type" in safe
            and not self._policy.allows(safe["submitted_by_role"], safe["delivery_stage"], safe["deliverable_type"])
        ):
            reasons.append("ROLE_DENIED")

        linked_handover = (
            self._ledger.handovers.get(project.handover_id)
            if project is not None and project.handover_id is not None
            else None
        )
        legacy = bool(
            project is not None
            and (project.legacy_grandfathered or (linked_handover is not None and linked_handover.legacy_grandfathered))
        )

        # Audit and exit on any validation/authorization failure before canonicalizing payload.
        if reasons:
            return self._finish(DECISION_REJECTED, tuple(dict.fromkeys(reasons)), safe, None, (), legacy)

        canonical = _canonical_request(payload, safe["submitted_by_role"])
        if safe["request_id"] in self._by_request:
            prior_canonical, prior_entry, _prior_decision = self._by_request[safe["request_id"]]
            if prior_canonical == canonical and prior_entry is not None:
                return self._finish(DECISION_DUPLICATE, (), safe, prior_entry, (), legacy)
            return self._finish(DECISION_REJECTED, ("REQUEST_ID_CONFLICT",), safe, None, (), legacy)

        dedupe = (safe["project_id"], safe["deliverable_type"], safe["artifact_sha256"])
        if dedupe in self._by_dedupe:
            prior = self._by_dedupe[dedupe]
            self._by_request[safe["request_id"]] = (canonical, prior, DECISION_DUPLICATE)
            return self._finish(DECISION_DUPLICATE, (), safe, prior, (), legacy)

        entry_id = f"DLV-SYN-{len(self._entries) + 1:06d}"
        entry = DeliverableEntry(
            entry_id=entry_id,
            request_id=safe["request_id"],
            project_id=safe["project_id"],
            delivery_stage=safe["delivery_stage"],
            deliverable_type=safe["deliverable_type"],
            artifact_ref=payload["artifact_ref"],
            artifact_sha256=safe["artifact_sha256"],
            submitted_by_role=safe["submitted_by_role"],
            submitted_on=payload["submitted_on"],
            legacy_in_flight=legacy,
            status=FIXED_STATUS,
        )
        self._entries[entry_id] = entry
        self._by_dedupe[dedupe] = entry_id
        self._by_request[safe["request_id"]] = (canonical, entry_id, DECISION_ACCEPTED)
        warnings = ("LEGACY_IN_FLIGHT_FLAGGED",) if legacy else ()
        return self._finish(DECISION_ACCEPTED, (), safe, entry_id, warnings, legacy)

    def _finish(
        self,
        decision: str,
        reasons: tuple[str, ...],
        safe: Mapping[str, Any],
        entry_id: str | None,
        warnings: tuple[str, ...],
        legacy: bool = False,
    ) -> RegistrationResult:
        seq = len(self._audit)
        prev = self._audit[-1].event_hash if self._audit else GENESIS_HASH
        fields_ = {
            "seq": seq,
            "as_of": self._as_of.isoformat(),
            "contract_id": CONTRACT_ID,
            "decision": decision,
            "reasons": list(reasons),
            "request_id": safe.get("request_id"),
            "project_id": safe.get("project_id"),
            "delivery_stage": safe.get("delivery_stage"),
            "deliverable_type": safe.get("deliverable_type"),
            "submitted_by_role": safe.get("submitted_by_role"),
            "artifact_sha256": safe.get("artifact_sha256"),
            "entry_id": entry_id,
            "status": FIXED_STATUS if decision in (DECISION_ACCEPTED, DECISION_DUPLICATE) else None,
            "legacy_in_flight": legacy,
            "policy_confirmed": self._policy.confirmed,
            "prev_hash": prev,
        }
        event_hash = _event_digest(fields_)
        self._audit.append(AuditEvent(**{**fields_, "reasons": tuple(reasons)}, event_hash=event_hash))
        return RegistrationResult(
            decision=decision,
            reasons=reasons,
            entry_id=entry_id,
            warnings=warnings,
            audit_seq=seq,
        )
