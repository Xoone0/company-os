"""Track 1A candidate: dedicated ready-only Workflow MCP entry point (`wf_deliverable_register_ready`).

Built directly against the field-verified FNOS Workflow MCP interface (baseline `0bdb4f8`,
`docs/WORKFLOW_MCP_INTERFACE.md`):
- Legacy write tool `wf_deliverable_add`: all string inputs, required `(project_id, name, role)`,
  optional `(path, note, status, stage, actor)`, `status` in `{"ready", "waived"}`.
  **MUST ALWAYS remain excluded from Hermes allowlists** (even after `DEC-03`, which governs only
  a future dedicated waiver tool) because it mixes `ready`/`waived` and accepts untrusted client
  `role` / `actor` with only service-level Bearer confirmed.
- Verified read-only tools: `wf_deliverables(project_id, stage?)`, `wf_project_get(project_id)`,
  `wf_capabilities()`.
- Verified 10-stage sequence:
  `signed -> contract_check -> project_created -> handoff -> planning -> dispatched ->
   executing -> writeback -> acceptance -> closed`.
- Verified 4-role vocabulary: `sales`, `project`, `technical`, `boss`.

Security & Fail-Closed Guardrails:
- Offline synthetic only (`ExecutionMode.SYNTHETIC_OFFLINE`); refuses non-synthetic catalogs,
  non-synthetic backends, `WorkflowRolePolicy(confirmed=True)` (pending `DEC-06`), and any
  live/service-Bearer-only caller binding (backend user/role binding is still unverified).
- Dedicated ready-only tool accepts ONLY client strings `(project_id, name)` plus optional
  `(stage, path, note)`. Rejects explicit `null` on optional fields, rejects client `status`
  (`status="waived"` -> `WAIVER_PENDING_DEC_03`, others -> `STATUS_SERVER_FIXED`), rejects
  client `role`/`actor` (`CLIENT_IDENTITY_FIELD_FORBIDDEN`), and rejects `waiver*` keys.
- Caller identity (`VerifiedCallerContext`) MUST be injected out-of-band by the server auth
  layer; missing, unverified, or `service_bearer_only` context is rejected and audited.
- Downstream `wf_deliverable_add` invocation always hard-fixes `status="ready"` and injects
  server-verified `role`, `actor`, and `stage`, relying on an atomic backend contract that
  re-verifies the project's current stage and uniqueness on `(project_id, stage, name)` under
  concurrency so identical concurrent keys write at most once.
- Read failure envelopes and read exceptions fail closed with structured `REJECTED` results and
  audit records, blocking all writes. Uncertain downstream write outcomes (exceptions, malformed
  responses, or error envelopes without explicit pre-commit `committed=False` proof) return
  structured `MANUAL_REVIEW` (`BACKEND_WRITE_UNCERTAIN`) and audit without blind retries.
- All regex checks use `fullmatch()` to reject trailing newlines; rejected requests audit and
  exit before touching downstream writes or serialization. Audit chain verification detects
  internal tampering/head truncation on its own and additionally detects tail truncation, total
  erasure, and tail-fork replacement when verified against an independent `WorkflowAuditAnchor`.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import date
import hashlib
import json
import re
import threading
from types import MappingProxyType
from typing import Any, Protocol, runtime_checkable

from adapters.crm_adapter import SYNTHETIC_MARKER
from maintenance_service import ExecutionMode, ExecutionModeError

CONTRACT_ID = "C-DELIVERABLE-001"
CONTRACT_VERSION = "v0.1-candidate"

# Verified live Workflow MCP tools & guard constants.
LEGACY_UNSAFE_TOOL_NAME = "wf_deliverable_add"
CANDIDATE_READY_TOOL_NAME = "wf_deliverable_register_ready"
READONLY_WORKFLOW_TOOLS = frozenset({"wf_deliverables", "wf_project_get", "wf_capabilities"})
FIXED_STATUS = "ready"

# Verified FNOS Workflow MCP 10-stage order and 4-role vocabulary.
WORKFLOW_STAGES: tuple[str, ...] = (
    "signed",
    "contract_check",
    "project_created",
    "handoff",
    "planning",
    "dispatched",
    "executing",
    "writeback",
    "acceptance",
    "closed",
)
WORKFLOW_STAGE_SET = frozenset(WORKFLOW_STAGES)
WORKFLOW_STAGE_INDEX = MappingProxyType({stage: idx for idx, stage in enumerate(WORKFLOW_STAGES)})

WORKFLOW_ROLES = frozenset({"sales", "project", "technical", "boss"})

# Offline-only synthetic caller auth binding; live user/role binding beyond service Bearer is unverified.
AUTH_BINDING_SYNTHETIC_VERIFIED = "synthetic_verified_caller"
AUTH_BINDING_SERVICE_BEARER_ONLY = "service_bearer_only"

DECISION_ACCEPTED = "ACCEPTED"
DECISION_DUPLICATE = "DUPLICATE"
DECISION_REJECTED = "REJECTED"
DECISION_MANUAL_REVIEW = "MANUAL_REVIEW"

GENESIS_HASH = "0" * 64

REQUIRED_CLIENT_FIELDS = ("project_id", "name")
OPTIONAL_CLIENT_FIELDS = ("stage", "path", "note")
ALLOWED_CLIENT_FIELDS = frozenset(REQUIRED_CLIENT_FIELDS + OPTIONAL_CLIENT_FIELDS)
FORBIDDEN_IDENTITY_FIELDS = frozenset({"role", "actor"})

NOTE_MAX_LEN = 200

# All field patterns are evaluated with fullmatch() so trailing newlines are strictly rejected.
_PROJECT_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{1,63}")
_DELIVERABLE_NAME_RE = re.compile(r"[a-z][a-z0-9_]{1,63}")
_ACTOR_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{2,63}")
_PATH_RE = re.compile(r"synthetic://[a-z][a-z0-9_-]{0,31}(?:/[A-Za-z0-9][A-Za-z0-9._-]{0,63}){1,7}")
_IPV4_RE = re.compile(r"(?:^|[^0-9])\d{1,3}(?:\.\d{1,3}){3}(?:$|[^0-9])")
_EMAIL_RE = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")
_URL_RE = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://")
_LONG_DIGIT_RUN_RE = re.compile(r"\d(?:[\s().-]*\d){6,}")
_CTRL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")

REASON_MESSAGES = MappingProxyType({
    "PAYLOAD_NOT_MAPPING": "工具入参必须是映射对象",
    "UNVERIFIED_CALLER_CONTEXT": "缺少或无效的服务端已验证调用者上下文（仅服务级 Bearer 不可代表用户/角色）",
    "WAIVER_PENDING_DEC_03": "豁免待 DEC-03：独立登记入口禁止 status=waived 或任何豁免字段",
    "STATUS_SERVER_FIXED": "status 由服务端固定为 ready，不接受客户端传入",
    "CLIENT_IDENTITY_FIELD_FORBIDDEN": "role 与 actor 由服务端已验证上下文注入，禁止客户端传入",
    "UNKNOWN_FIELD": "存在契约外字段",
    "MISSING_FIELD": "缺少必填字符串字段（project_id / name）",
    "INVALID_PROJECT_ID": "project_id 格式无效",
    "INVALID_DELIVERABLE_NAME": "name 格式无效",
    "INVALID_STAGE": "stage 不在已核实的 Workflow MCP 阶段词表中",
    "INVALID_PATH": "path 必须是受控 synthetic:// 引用字符串",
    "INVALID_NOTE": "note 必须是不超过 200 字的单行字符串",
    "NOTE_CONTAINS_CONTACT_OR_URL": "note 不得包含邮箱、电话或链接",
    "UNKNOWN_PROJECT": "wf_project_get 未找到目标项目",
    "INVALID_PROJECT_STAGE": "wf_project_get 返回的项目阶段无效",
    "PROJECT_CLOSED": "项目已处于 closed 终态，禁止登记新交付物",
    "STAGE_MISMATCH": "客户端 stage 与项目当前阶段不一致",
    "DELIVERABLE_NOT_REQUIRED_FOR_STAGE": "当前阶段必交物目录未要求此交付物（生产目录待确认）",
    "ROLE_DENIED": "角色策略未授权该登记（生产角色矩阵待 DEC-06）",
    "DELIVERABLE_ALREADY_READY_CONFLICT": "该阶段同名交付物已为 ready 且 path 冲突，转人工核实",
    "PRIOR_WAIVER_REQUIRES_REVIEW": "该阶段同名交付物存在既有 waived 记录，须人工核实后再变更",
    "BACKEND_READ_ERROR": "Workflow MCP 只读查询返回错误、异常或无效结构",
    "BACKEND_WRITE_ERROR": "Workflow MCP 下游写入在提交前明确拒收",
    "BACKEND_WRITE_UNCERTAIN": "Workflow MCP 写入结果不确定（可能已落库），转人工核实并先以只读 wf_deliverables 对账，禁止盲目重试",
})


class WorkflowReadyEntryError(ValueError):
    """Raised on structural misconfiguration of the Track 1A ready-only entry point."""


@dataclass(frozen=True)
class VerifiedCallerContext:
    """Server-injected caller identity (never constructed from untrusted client tool arguments)."""

    actor_id: str
    role: str
    auth_binding: str


@dataclass(frozen=True)
class WorkflowDeliverableCatalog:
    """Verified 10-stage -> required deliverable names. Live catalog still pending confirmation."""

    requirements: Mapping[str, frozenset[str]]
    source: str = "synthetic_fixture"

    @classmethod
    def from_fixture(cls, payload: Any) -> WorkflowDeliverableCatalog:
        if not isinstance(payload, Mapping):
            raise WorkflowReadyEntryError("workflow catalog fixture must be a mapping")
        if _is_error_envelope(payload):
            raise WorkflowReadyEntryError("workflow catalog fixture error envelope rejected")
        if payload.get("_fixture_marker") != SYNTHETIC_MARKER:
            raise WorkflowReadyEntryError("workflow catalog fixture requires synthetic _fixture_marker")
        raw = payload.get("requirements")
        if not isinstance(raw, Mapping) or not raw:
            raise WorkflowReadyEntryError("workflow catalog fixture requires non-empty requirements")
        reqs: dict[str, frozenset[str]] = {}
        for stage, names in raw.items():
            if stage not in WORKFLOW_STAGE_SET:
                raise WorkflowReadyEntryError(f"catalog stage {stage!r} is not in verified WORKFLOW_STAGES")
            if not isinstance(names, list) or not all(
                isinstance(n, str) and _DELIVERABLE_NAME_RE.fullmatch(n) for n in names
            ):
                raise WorkflowReadyEntryError(f"catalog stage {stage!r} must list valid deliverable name tokens")
            if len(set(names)) != len(names):
                raise WorkflowReadyEntryError(f"catalog stage {stage!r} contains duplicate deliverable names")
            if stage == "closed" and names:
                raise WorkflowReadyEntryError("closed terminal stage cannot require deliverables")
            reqs[stage] = frozenset(names)
        return cls(requirements=MappingProxyType(reqs))

    def requires(self, stage: str, name: str) -> bool:
        return name in self.requirements.get(stage, frozenset())

    def known_name(self, name: str) -> bool:
        return any(name in names for names in self.requirements.values())


@dataclass(frozen=True)
class WorkflowRolePolicy:
    """Injected role gate over verified WORKFLOW_ROLES. Default is deny-all (`DEC-06`)."""

    grants: Mapping[str, frozenset[tuple[str, str]]] = field(
        default_factory=lambda: MappingProxyType({})
    )
    confirmed: bool = False
    decision_ref: str = "DEC-06"

    def __post_init__(self) -> None:
        if type(self.confirmed) is not bool:
            raise WorkflowReadyEntryError("policy confirmed flag must be a boolean")
        if not isinstance(self.grants, Mapping):
            raise WorkflowReadyEntryError("policy grants must be a mapping")
        for role, pairs in self.grants.items():
            if role not in WORKFLOW_ROLES:
                raise WorkflowReadyEntryError(f"policy role {role!r} is not in verified WORKFLOW_ROLES")
            if not isinstance(pairs, (frozenset, set)):
                raise WorkflowReadyEntryError(f"policy grants for {role!r} must be a set of (stage, name) pairs")
            for pair in pairs:
                if (
                    not isinstance(pair, tuple)
                    or len(pair) != 2
                    or pair[0] not in WORKFLOW_STAGE_SET
                    or pair[0] == "closed"
                    or not isinstance(pair[1], str)
                    or not _DELIVERABLE_NAME_RE.fullmatch(pair[1])
                ):
                    raise WorkflowReadyEntryError(f"invalid policy grant pair {pair!r} for {role!r}")

    @classmethod
    def deny_all(cls) -> WorkflowRolePolicy:
        return cls()

    @classmethod
    def synthetic_candidate(
        cls, grants: Mapping[str, list[tuple[str, str]] | set[tuple[str, str]]]
    ) -> WorkflowRolePolicy:
        """Build an explicitly unconfirmed policy for offline tests only."""
        if not isinstance(grants, Mapping):
            raise WorkflowReadyEntryError("policy grants must be a mapping")
        frozen: dict[str, frozenset[tuple[str, str]]] = {}
        for role, pairs in grants.items():
            if role not in WORKFLOW_ROLES:
                raise WorkflowReadyEntryError(f"policy role {role!r} is not in verified WORKFLOW_ROLES")
            if not isinstance(pairs, (list, set, frozenset, tuple)):
                raise WorkflowReadyEntryError(f"policy grants for {role!r} must be an iterable of (stage, name) pairs")
            frozen[role] = frozenset(pairs)
        return cls(grants=MappingProxyType(frozen), confirmed=False)

    def allows(self, role: str, stage: str, name: str) -> bool:
        return (stage, name) in self.grants.get(role, frozenset())


@runtime_checkable
class WorkflowBackend(Protocol):
    """Offline protocol mirroring the verified FNOS Workflow MCP tool primitives.

    Atomic write contract required for `wf_deliverable_add(args)` (which Track 1A invokes with
    server-fixed `status="ready"` and verified `stage`/`role`/`actor`):
    1. Re-verify project existence, valid non-`closed` current stage, and `args["stage"] == current_stage`
       atomically with the write (rejecting concurrent stage transitions before mutating state).
    2. Enforce uniqueness on `(project_id, stage, name)` atomically under concurrency:
       - Prior `waived` -> `{"ok": False, "committed": False, "outcome": "PRIOR_WAIVER_REQUIRES_REVIEW"}`;
       - Existing `ready` with different `path` ->
         `{"ok": False, "committed": False, "outcome": "DELIVERABLE_ALREADY_READY_CONFLICT"}`;
       - Existing `ready` with matching `path` -> idempotent
         `{"ok": True, "outcome": "DUPLICATE", "deliverable_id": <existing>, "status": "ready"}`
         with **zero** extra writes;
       - Fresh key -> single write returning
         `{"ok": True, "outcome": "ACCEPTED", "deliverable_id": <new>, "status": "ready"}`.
    3. Pre-commit refusals MUST explicitly set `{"ok": False, "committed": False, ...}`; any
       exception or response lacking explicit `committed=False` proof is treated by the entry point
       as an uncertain write (`MANUAL_REVIEW` / `BACKEND_WRITE_UNCERTAIN`), never blindly retried.
    """

    @property
    def source(self) -> str: ...

    def wf_capabilities(self) -> Mapping[str, Any]: ...

    def wf_project_get(self, project_id: str) -> Mapping[str, Any] | None: ...

    def wf_deliverables(self, project_id: str, stage: str | None = None) -> Mapping[str, Any]: ...

    def wf_deliverable_add(self, args: Mapping[str, str]) -> Mapping[str, Any]: ...


class SyntheticWorkflowBackend:
    """Thread-safe in-memory synthetic Workflow MCP backend enforcing atomic stage & uniqueness."""

    source: str = "synthetic_offline"

    def __init__(
        self,
        projects: Mapping[str, Mapping[str, Any]],
        deliverables: Mapping[str, list[dict[str, str]]] | None = None,
        *,
        fail_project_get: bool = False,
        fail_deliverables: bool = False,
        fail_add: bool = False,
    ) -> None:
        self._lock = threading.Lock()
        self._projects: dict[str, dict[str, Any]] = {
            pid: dict(info) for pid, info in projects.items()
        }
        self._deliverables: dict[str, list[dict[str, str]]] = {
            pid: [dict(item) for item in items]
            for pid, items in (deliverables or {}).items()
        }
        self._write_calls: list[dict[str, str]] = []
        self._fail_project_get = fail_project_get
        self._fail_deliverables = fail_deliverables
        self._fail_add = fail_add
        self._next_id_seq = 1
        self._allocated_ids: set[str] = set()
        self._record_existing_ids_locked()

    def _record_existing_ids_locked(self) -> None:
        for items in self._deliverables.values():
            for item in items:
                if isinstance(item, Mapping):
                    for key in ("deliverable_id", "id"):
                        val = item.get(key)
                        if isinstance(val, str) and val:
                            self._allocated_ids.add(val)

    def _allocate_deliverable_id_locked(self) -> str:
        self._record_existing_ids_locked()
        while True:
            candidate = f"WFD-SYN-{self._next_id_seq:06d}"
            self._next_id_seq += 1
            if candidate not in self._allocated_ids:
                self._allocated_ids.add(candidate)
                return candidate

    @property
    def write_calls(self) -> tuple[Mapping[str, str], ...]:
        with self._lock:
            return tuple(MappingProxyType(dict(c)) for c in self._write_calls)

    def set_project_stage(self, project_id: str, stage: str) -> None:
        """Atomically update a synthetic project's stage (for offline TOCTOU regression tests)."""
        with self._lock:
            if project_id not in self._projects:
                raise KeyError(f"unknown synthetic project {project_id!r}")
            self._projects[project_id]["stage"] = stage

    def wf_capabilities(self) -> Mapping[str, Any]:
        return {
            "stages": list(WORKFLOW_STAGES),
            "roles": sorted(WORKFLOW_ROLES),
            "readonly_tools": sorted(READONLY_WORKFLOW_TOOLS),
            "ready_register_tool": CANDIDATE_READY_TOOL_NAME,
            "legacy_excluded_tools": [LEGACY_UNSAFE_TOOL_NAME],
            "waiver_enabled": False,
        }

    def wf_project_get(self, project_id: str) -> Mapping[str, Any] | None:
        if self._fail_project_get:
            return {"ok": False, "error": "synthetic_backend_read_failure"}
        with self._lock:
            proj = self._projects.get(project_id)
            return dict(proj) if proj is not None else None

    def wf_deliverables(self, project_id: str, stage: str | None = None) -> Mapping[str, Any]:
        if self._fail_deliverables:
            return {"ok": False, "error": "synthetic_backend_deliverables_failure"}
        with self._lock:
            items = list(self._deliverables.get(project_id, []))
            if stage is not None:
                items = [item for item in items if item.get("stage") == stage]
            return {"project_id": project_id, "items": [dict(i) for i in items]}

    def wf_deliverable_add(self, args: Mapping[str, str]) -> Mapping[str, Any]:
        if self._fail_add:
            return {"ok": False, "committed": False, "error": "synthetic_backend_write_failure"}
        if not isinstance(args, Mapping) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in args.items()
        ):
            return {
                "ok": False,
                "committed": False,
                "error": "all wf_deliverable_add arguments must be strings",
            }
        project_id = args.get("project_id", "")
        name = args.get("name", "")
        role = args.get("role", "")
        stage = args.get("stage", "")
        status = args.get("status", "")
        if (
            not project_id.strip()
            or not name.strip()
            or role not in WORKFLOW_ROLES
            or stage not in WORKFLOW_STAGE_SET
            or status not in (FIXED_STATUS, "waived")
        ):
            return {
                "ok": False,
                "committed": False,
                "error": "invalid wf_deliverable_add arguments",
            }

        incoming_path = args.get("path")
        norm_incoming_path = incoming_path if incoming_path not in (None, "") else None

        with self._lock:
            proj = self._projects.get(project_id)
            if proj is None:
                return {
                    "ok": False,
                    "committed": False,
                    "outcome": "UNKNOWN_PROJECT",
                    "error": "project not found",
                }
            if "project_id" in proj and proj.get("project_id") != project_id:
                return {
                    "ok": False,
                    "committed": False,
                    "outcome": "BACKEND_READ_ERROR",
                    "error": "project id mismatch",
                }
            current_stage = proj.get("stage")
            if not isinstance(current_stage, str) or current_stage not in WORKFLOW_STAGE_SET:
                return {
                    "ok": False,
                    "committed": False,
                    "outcome": "INVALID_PROJECT_STAGE",
                    "error": "invalid project stage",
                }
            if current_stage == "closed":
                return {
                    "ok": False,
                    "committed": False,
                    "outcome": "PROJECT_CLOSED",
                    "error": "project is closed",
                }
            if stage != current_stage:
                return {
                    "ok": False,
                    "committed": False,
                    "outcome": "STAGE_MISMATCH",
                    "error": "project stage changed concurrently",
                }

            existing_items = self._deliverables.get(project_id, [])
            matching: list[dict[str, Any]] = []
            for item in existing_items:
                if not isinstance(item, Mapping) or _is_error_envelope(item):
                    return {
                        "ok": False,
                        "committed": False,
                        "outcome": "BACKEND_READ_ERROR",
                        "error": "corrupt deliverable entry",
                    }
                if "project_id" in item and item.get("project_id") != project_id:
                    return {
                        "ok": False,
                        "committed": False,
                        "outcome": "BACKEND_READ_ERROR",
                        "error": "deliverable project_id mismatch",
                    }
                item_stage = item.get("stage")
                if item_stage is not None:
                    if not isinstance(item_stage, str) or item_stage not in WORKFLOW_STAGE_SET:
                        return {
                            "ok": False,
                            "committed": False,
                            "outcome": "BACKEND_READ_ERROR",
                            "error": "corrupt deliverable stage",
                        }
                    stage_matches = item_stage == stage
                else:
                    stage_matches = True
                if item.get("name") == name and stage_matches:
                    matching.append(item)

            duplicate_id: str | None = None
            for item in matching:
                st = item.get("status")
                if st not in (FIXED_STATUS, "waived"):
                    return {
                        "ok": False,
                        "committed": False,
                        "outcome": "BACKEND_READ_ERROR",
                        "error": "corrupt deliverable status",
                    }
                if st == "waived":
                    return {
                        "ok": False,
                        "committed": False,
                        "outcome": "PRIOR_WAIVER_REQUIRES_REVIEW",
                        "error": "prior waiver exists",
                    }
                raw_existing_path = item.get("path")
                if raw_existing_path is not None and not isinstance(raw_existing_path, str):
                    return {
                        "ok": False,
                        "committed": False,
                        "outcome": "BACKEND_READ_ERROR",
                        "error": "corrupt deliverable path",
                    }
                norm_existing_path = raw_existing_path if raw_existing_path not in (None, "") else None
                if norm_existing_path != norm_incoming_path:
                    return {
                        "ok": False,
                        "committed": False,
                        "outcome": "DELIVERABLE_ALREADY_READY_CONFLICT",
                        "error": "existing ready deliverable path conflict",
                    }
                item_id = _extract_valid_deliverable_id(item)
                if item_id is None:
                    return {
                        "ok": False,
                        "committed": False,
                        "outcome": "BACKEND_READ_ERROR",
                        "error": "existing ready deliverable missing or invalid identifier",
                    }
                if duplicate_id is not None and duplicate_id != item_id:
                    return {
                        "ok": False,
                        "committed": False,
                        "outcome": "BACKEND_READ_ERROR",
                        "error": "conflicting duplicate ready deliverable identifiers",
                    }
                duplicate_id = item_id

            if matching:
                if status != FIXED_STATUS:
                    return {
                        "ok": False,
                        "committed": False,
                        "outcome": "DELIVERABLE_ALREADY_READY_CONFLICT",
                        "error": "existing ready deliverable conflicts with non-ready write",
                    }
                assert duplicate_id is not None
                return {
                    "ok": True,
                    "outcome": DECISION_DUPLICATE,
                    "deliverable_id": duplicate_id,
                    "status": FIXED_STATUS,
                }

            record = dict(args)
            record_id = self._allocate_deliverable_id_locked()
            self._write_calls.append(dict(args))
            stored = dict(record, deliverable_id=record_id)
            self._deliverables.setdefault(project_id, []).append(stored)
            return {
                "ok": True,
                "outcome": DECISION_ACCEPTED,
                "deliverable_id": record_id,
                "status": record["status"],
            }


@dataclass(frozen=True)
class WorkflowRegistrationResult:
    decision: str
    reasons: tuple[str, ...]
    deliverable_id: str | None
    project_id: str | None
    stage: str | None
    name: str | None
    status: str | None
    audit_seq: int

    @property
    def messages(self) -> tuple[str, ...]:
        return tuple(REASON_MESSAGES[r] for r in self.reasons)


@dataclass(frozen=True)
class WorkflowAuditEvent:
    """Desensitized, hash-chained audit event. Never contains note text, path or raw rejected values."""

    seq: int
    as_of: str
    contract_id: str
    tool_name: str
    decision: str
    reasons: tuple[str, ...]
    project_id: str | None
    stage: str | None
    deliverable_name: str | None
    caller_role: str | None
    caller_actor_id: str | None
    caller_auth_binding: str | None
    forced_status: str | None
    deliverable_id: str | None
    policy_confirmed: bool
    prev_hash: str
    event_hash: str


@dataclass(frozen=True)
class WorkflowAuditAnchor:
    """Independent trusted chain-tip anchor `(count, head_hash)` for detecting tail truncation/erasure."""

    count: int
    head_hash: str


def _event_digest(fields: Mapping[str, Any]) -> str:
    canonical = json.dumps(fields, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _hashable_fields(event: WorkflowAuditEvent) -> dict[str, Any]:
    data = asdict(event)
    data.pop("event_hash")
    data["reasons"] = list(event.reasons)
    return data


def verify_workflow_audit_chain(
    events: Sequence[WorkflowAuditEvent],
    *,
    expected_anchor: WorkflowAuditAnchor | None = None,
) -> bool:
    """Verify hash-chained audit events.

    Guarantee scope:
    - Without `expected_anchor`: verifies internal prefix integrity only (`seq` continuity from 0,
      `prev_hash` linkage from `GENESIS_HASH`, and each `event_hash` digest). Detects mid-chain
      tampering, reordering, forged head, and head truncation, but CANNOT by itself detect tail
      truncation or total log erasure.
    - With an independent trusted `expected_anchor` (`WorkflowAuditAnchor(count, head_hash)` held
      outside the mutable log stream): additionally detects tail truncation, complete erasure,
      extra appended events, and tail-fork replacement.
    """
    if isinstance(events, (str, bytes)) or not isinstance(events, Sequence):
        return False
    prev = GENESIS_HASH
    for idx, ev in enumerate(events):
        if not isinstance(ev, WorkflowAuditEvent) or ev.seq != idx or ev.prev_hash != prev:
            return False
        if _event_digest(_hashable_fields(ev)) != ev.event_hash:
            return False
        prev = ev.event_hash
    if expected_anchor is not None:
        if not isinstance(expected_anchor, WorkflowAuditAnchor):
            return False
        if type(expected_anchor.count) is not int or expected_anchor.count < 0:
            return False
        if not isinstance(expected_anchor.head_hash, str):
            return False
        if len(events) != expected_anchor.count or prev != expected_anchor.head_hash:
            return False
    return True


def candidate_tool_descriptor() -> dict[str, Any]:
    """Return the candidate MCP tool schema for the dedicated ready-only registration entry point."""
    return {
        "name": CANDIDATE_READY_TOOL_NAME,
        "description": (
            "Register a project deliverable with server-fixed status='ready' using server-verified "
            "caller identity. Does not accept status, role, actor, or waiver fields."
        ),
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "required": list(REQUIRED_CLIENT_FIELDS),
            "properties": {
                "project_id": {"type": "string", "description": "Target project ID"},
                "name": {"type": "string", "description": "Required deliverable name token"},
                "stage": {
                    "type": "string",
                    "enum": [s for s in WORKFLOW_STAGES if s != "closed"],
                    "description": "Optional stage assertion; must match current project stage",
                },
                "path": {"type": "string", "description": "Optional controlled artifact reference"},
                "note": {"type": "string", "description": "Optional short single-line note (no PII/URLs)"},
            },
        },
        "server_enforced": {
            "fixed_status": FIXED_STATUS,
            "injected_fields": ["role", "actor", "stage", "status"],
            "excluded_legacy_tool": LEGACY_UNSAFE_TOOL_NAME,
        },
    }


_ALLOWLIST_TOOL_RE = re.compile(r"[A-Za-z][A-Za-z0-9_.-]{1,63}")


def validate_allowlist_safety(
    allowlist: Sequence[str],
    *,
    dec03_waiver_authorized: bool = False,
) -> tuple[str, ...]:
    """Return safety violations for a Hermes Workflow MCP allowlist (empty tuple == safe).

    The legacy mixed tool `wf_deliverable_add` is ALWAYS forbidden (even when
    `dec03_waiver_authorized=True`), because `DEC-03` governs only a future dedicated waiver entry
    point and never authorizes exposing legacy mixed-status / client-identity writes.
    """
    if isinstance(allowlist, (str, bytes)) or not isinstance(allowlist, Sequence):
        raise TypeError("allowlist must be a sequence of tool names")
    if type(dec03_waiver_authorized) is not bool:
        raise TypeError("dec03_waiver_authorized must be a bool")
    violations: list[str] = []
    for tool in allowlist:
        if not isinstance(tool, str) or not _ALLOWLIST_TOOL_RE.fullmatch(tool):
            violations.append("INVALID_TOOL_NAME_IN_ALLOWLIST")
            continue
        lower = tool.lower()
        if lower == LEGACY_UNSAFE_TOOL_NAME:
            violations.append(f"LEGACY_UNSAFE_TOOL_FORBIDDEN:{tool}")
            continue
        if not dec03_waiver_authorized and "waiv" in lower:
            violations.append(f"WAIVER_EXPOSED_BEFORE_DEC_03:{tool}")
    return tuple(dict.fromkeys(violations))


def _is_valid_path(path: str) -> bool:
    if not _PATH_RE.fullmatch(path) or ".." in path or _IPV4_RE.search(path):
        return False
    segments = path[len("synthetic://"):].split("/")
    return all(seg not in ("", ".", "..") for seg in segments)


def _note_issue(note: Any) -> str | None:
    if not isinstance(note, str) or len(note) > NOTE_MAX_LEN or _CTRL_CHAR_RE.search(note):
        return "INVALID_NOTE"
    if _EMAIL_RE.search(note) or _URL_RE.search(note) or _LONG_DIGIT_RUN_RE.search(note):
        return "NOTE_CONTAINS_CONTACT_OR_URL"
    return None


def _is_valid_deliverable_id(value: Any) -> bool:
    return (
        isinstance(value, str)
        and bool(value.strip())
        and value == value.strip()
        and not _CTRL_CHAR_RE.search(value)
    )


def _extract_valid_deliverable_id(item: Mapping[str, Any]) -> str | None:
    """Extract and validate a deliverable identifier consistently across read and atomic backend paths."""
    has_did = "deliverable_id" in item
    has_id = "id" in item
    if has_did:
        did = item.get("deliverable_id")
        if not _is_valid_deliverable_id(did):
            return None
        if has_id:
            alt_id = item.get("id")
            if not _is_valid_deliverable_id(alt_id) or alt_id != did:
                return None
        return did
    if has_id:
        alt_id = item.get("id")
        return alt_id if _is_valid_deliverable_id(alt_id) else None
    return None


_ERROR_STATUS_VALUES = frozenset({
    "error",
    "err",
    "fail",
    "failed",
    "failure",
    "denied",
    "rejected",
    "timeout",
    "unavailable",
    "unknown",
})
_OK_NUMERIC_CODES = frozenset({0, 200, 100200})
_ATOMIC_PRECOMMIT_REJECTION_OUTCOMES = frozenset({
    "UNKNOWN_PROJECT",
    "INVALID_PROJECT_STAGE",
    "PROJECT_CLOSED",
    "STAGE_MISMATCH",
    "DELIVERABLE_ALREADY_READY_CONFLICT",
    "PRIOR_WAIVER_REQUIRES_REVIEW",
    "BACKEND_READ_ERROR",
})


def _is_error_envelope(doc: Any) -> bool:
    """Return True if a mapping carries any MCP/backend error or failure indicator."""
    if not isinstance(doc, Mapping):
        return False
    if "error" in doc or "errors" in doc or "error_code" in doc or "error_message" in doc:
        return True
    if "ok" in doc and doc.get("ok") is not True:
        return True
    if "success" in doc and doc.get("success") is not True:
        return True
    if "isError" in doc and doc.get("isError") is not False:
        return True
    if "is_error" in doc and doc.get("is_error") is not False:
        return True
    if "status" in doc:
        st = doc.get("status")
        if (
            st is False
            or st is None
            or (type(st) is int and st not in _OK_NUMERIC_CODES)
            or (isinstance(st, str) and st.strip().lower() in _ERROR_STATUS_VALUES)
        ):
            return True
    if "code" in doc:
        code = doc.get("code")
        if type(code) is not int or code not in _OK_NUMERIC_CODES:
            return True
    return False


class WorkflowReadyEntryPoint:
    """Dedicated Track 1A ready-only Workflow MCP entry point (synthetic offline candidate)."""

    def __init__(
        self,
        backend: WorkflowBackend,
        catalog: WorkflowDeliverableCatalog,
        *,
        as_of: date,
        role_policy: WorkflowRolePolicy | None = None,
        mode: ExecutionMode = ExecutionMode.SYNTHETIC_OFFLINE,
    ) -> None:
        if not isinstance(mode, ExecutionMode) or mode is not ExecutionMode.SYNTHETIC_OFFLINE:
            raise ExecutionModeError(
                f"{CANDIDATE_READY_TOOL_NAME}: mode {mode!r} refused; live Workflow MCP wiring is unauthorized"
            )
        if not isinstance(backend, WorkflowBackend) or backend.source != "synthetic_offline":
            raise ExecutionModeError(
                f"{CANDIDATE_READY_TOOL_NAME}: SYNTHETIC_OFFLINE requires a synthetic_offline WorkflowBackend"
            )
        if not isinstance(catalog, WorkflowDeliverableCatalog):
            raise TypeError("catalog must be a WorkflowDeliverableCatalog")
        if catalog.source != "synthetic_fixture":
            raise ExecutionModeError(
                f"{CANDIDATE_READY_TOOL_NAME}: SYNTHETIC_OFFLINE refuses catalog source {catalog.source!r}"
            )
        if type(as_of) is not date:
            raise TypeError("as_of must be a datetime.date instance")
        if role_policy is not None and not isinstance(role_policy, WorkflowRolePolicy):
            raise TypeError("role_policy must be a WorkflowRolePolicy or None")
        if role_policy is not None and role_policy.confirmed:
            raise ExecutionModeError(
                f"{CANDIDATE_READY_TOOL_NAME}: SYNTHETIC_OFFLINE refuses confirmed WorkflowRolePolicy "
                f"(production role matrix pending {role_policy.decision_ref})"
            )
        self._backend = backend
        self._catalog = catalog
        self._as_of = as_of
        self._policy = role_policy if role_policy is not None else WorkflowRolePolicy.deny_all()
        self._audit_lock = threading.Lock()
        self._audit: list[WorkflowAuditEvent] = []
        self._audit_anchor = WorkflowAuditAnchor(count=0, head_hash=GENESIS_HASH)

    @property
    def audit_log(self) -> tuple[WorkflowAuditEvent, ...]:
        with self._audit_lock:
            return tuple(self._audit)

    @property
    def audit_anchor(self) -> WorkflowAuditAnchor:
        """Current independent trusted chain-tip anchor `(count, head_hash)`."""
        with self._audit_lock:
            return self._audit_anchor

    def audit_snapshot(self) -> tuple[tuple[WorkflowAuditEvent, ...], WorkflowAuditAnchor]:
        """Return a consistent `(events, anchor)` snapshot under the audit lock."""
        with self._audit_lock:
            return tuple(self._audit), self._audit_anchor

    def verify_capabilities(self) -> tuple[str, ...]:
        """Verify backend wf_capabilities() matches the verified FNOS stages/roles and keeps waivers disabled."""
        try:
            caps = self._backend.wf_capabilities()
        except Exception:
            return ("CAPABILITIES_READ_ERROR",)
        if _is_error_envelope(caps) or not isinstance(caps, Mapping):
            return ("CAPABILITIES_READ_ERROR",)
        issues: list[str] = []
        raw_stages = caps.get("stages")
        if not isinstance(raw_stages, list) or tuple(raw_stages) != WORKFLOW_STAGES:
            issues.append("STAGE_SEQUENCE_MISMATCH")
        raw_roles = caps.get("roles")
        if (
            not isinstance(raw_roles, list)
            or not all(isinstance(r, str) for r in raw_roles)
            or frozenset(raw_roles) != WORKFLOW_ROLES
        ):
            issues.append("ROLE_VOCABULARY_MISMATCH")
        if caps.get("waiver_enabled") is not False:
            issues.append("WAIVER_MUST_BE_DISABLED_BEFORE_DEC_03")
        raw_ro = caps.get("readonly_tools")
        if (
            not isinstance(raw_ro, list)
            or not all(isinstance(t, str) for t in raw_ro)
            or not READONLY_WORKFLOW_TOOLS.issubset(frozenset(raw_ro))
        ):
            issues.append("MISSING_READONLY_TOOLS")
        raw_allow = caps.get("allowlisted_tools")
        if raw_allow is not None:
            if not isinstance(raw_allow, list):
                issues.append("LEGACY_UNSAFE_TOOL_ALLOWLISTED")
            else:
                for violation in validate_allowlist_safety(raw_allow, dec03_waiver_authorized=False):
                    if violation.startswith("LEGACY_UNSAFE_TOOL_FORBIDDEN:"):
                        issues.append("LEGACY_UNSAFE_TOOL_ALLOWLISTED")
                    elif violation.startswith("WAIVER_EXPOSED_BEFORE_DEC_03:"):
                        issues.append("WAIVER_MUST_BE_DISABLED_BEFORE_DEC_03")
                    else:
                        issues.append(violation)
        return tuple(dict.fromkeys(issues))

    def register_ready(
        self,
        arguments: Any,
        *,
        caller: VerifiedCallerContext | None = None,
    ) -> WorkflowRegistrationResult:
        """Validate, authorize via server-injected caller, and register with server-fixed status='ready'."""
        safe: dict[str, Any] = {}
        reasons: list[str] = []

        # 1. Server-injected caller identity gate (never trust service-Bearer-only or client inputs).
        if (
            isinstance(caller, VerifiedCallerContext)
            and isinstance(caller.actor_id, str)
            and _ACTOR_ID_RE.fullmatch(caller.actor_id)
            and isinstance(caller.role, str)
            and caller.role in WORKFLOW_ROLES
            and caller.auth_binding == AUTH_BINDING_SYNTHETIC_VERIFIED
        ):
            safe["caller_actor_id"] = caller.actor_id
            safe["caller_role"] = caller.role
            safe["caller_auth_binding"] = caller.auth_binding
        else:
            reasons.append("UNVERIFIED_CALLER_CONTEXT")

        if not isinstance(arguments, Mapping):
            reasons.append("PAYLOAD_NOT_MAPPING")
            return self._finish(DECISION_REJECTED, tuple(dict.fromkeys(reasons)), safe, None)

        # 2. Strict client schema validation (forbid status, waiver*, role, actor, unknown/non-str keys).
        keys = list(arguments.keys())
        if any(isinstance(k, str) and k.lower().startswith("waiver") for k in keys):
            reasons.append("WAIVER_PENDING_DEC_03")
        if "status" in arguments:
            raw_status = arguments.get("status")
            if isinstance(raw_status, str) and raw_status.strip().lower() == "waived":
                reasons.append("WAIVER_PENDING_DEC_03")
            else:
                reasons.append("STATUS_SERVER_FIXED")
        if any(k in FORBIDDEN_IDENTITY_FIELDS for k in keys if isinstance(k, str)):
            reasons.append("CLIENT_IDENTITY_FIELD_FORBIDDEN")
        if any(
            not isinstance(k, str)
            or (
                k not in ALLOWED_CLIENT_FIELDS
                and k != "status"
                and k not in FORBIDDEN_IDENTITY_FIELDS
                and not k.lower().startswith("waiver")
            )
            for k in keys
        ):
            reasons.append("UNKNOWN_FIELD")

        # Required string fields.
        if any(
            not isinstance(arguments.get(k), str) or not arguments.get(k).strip()
            for k in REQUIRED_CLIENT_FIELDS
        ):
            reasons.append("MISSING_FIELD")

        raw_pid = arguments.get("project_id")
        valid_pid: str | None = None
        if isinstance(raw_pid, str) and raw_pid.strip():
            if _PROJECT_ID_RE.fullmatch(raw_pid):
                valid_pid = raw_pid
            else:
                reasons.append("INVALID_PROJECT_ID")

        raw_name = arguments.get("name")
        valid_name: str | None = None
        if isinstance(raw_name, str) and raw_name.strip():
            if _DELIVERABLE_NAME_RE.fullmatch(raw_name):
                valid_name = raw_name
                if self._catalog.known_name(raw_name):
                    safe["deliverable_name"] = raw_name
            else:
                reasons.append("INVALID_DELIVERABLE_NAME")

        # Optional string fields: explicit null is validated and rejected (all Workflow MCP inputs are strings).
        requested_stage: str | None = None
        if "stage" in arguments:
            raw_stage = arguments.get("stage")
            if isinstance(raw_stage, str) and raw_stage in WORKFLOW_STAGE_SET:
                requested_stage = raw_stage
                safe["stage"] = raw_stage
            else:
                reasons.append("INVALID_STAGE")

        valid_path: str | None = None
        if "path" in arguments:
            raw_path = arguments.get("path")
            if isinstance(raw_path, str) and _is_valid_path(raw_path):
                valid_path = raw_path
            else:
                reasons.append("INVALID_PATH")

        valid_note: str | None = None
        if "note" in arguments:
            raw_note = arguments.get("note")
            issue = _note_issue(raw_note)
            if issue:
                reasons.append(issue)
            else:
                valid_note = raw_note

        # Audit and exit early on any structural/caller/schema violation before calling backend.
        if reasons:
            return self._finish(DECISION_REJECTED, tuple(dict.fromkeys(reasons)), safe, None)

        assert valid_pid is not None and valid_name is not None

        # 3. Read-only project lookup via wf_project_get.
        try:
            project = self._backend.wf_project_get(valid_pid)
        except Exception:
            return self._finish(DECISION_REJECTED, ("BACKEND_READ_ERROR",), safe, None)
        if _is_error_envelope(project):
            return self._finish(DECISION_REJECTED, ("BACKEND_READ_ERROR",), safe, None)
        if project is None:
            return self._finish(DECISION_REJECTED, ("UNKNOWN_PROJECT",), safe, None)
        if not isinstance(project, Mapping):
            return self._finish(DECISION_REJECTED, ("BACKEND_READ_ERROR",), safe, None)
        if "project_id" in project and project.get("project_id") != valid_pid:
            return self._finish(DECISION_REJECTED, ("BACKEND_READ_ERROR",), safe, None)

        safe["project_id"] = valid_pid
        project_stage = project.get("stage")
        if not isinstance(project_stage, str) or project_stage not in WORKFLOW_STAGE_SET:
            return self._finish(DECISION_REJECTED, ("INVALID_PROJECT_STAGE",), safe, None)

        effective_stage = project_stage
        safe["stage"] = effective_stage
        if effective_stage == "closed":
            reasons.append("PROJECT_CLOSED")
        if requested_stage is not None and requested_stage != effective_stage:
            reasons.append("STAGE_MISMATCH")

        # 4. Stage deliverable catalog & DEC-06 role gate.
        if effective_stage != "closed":
            if not self._catalog.requires(effective_stage, valid_name):
                reasons.append("DELIVERABLE_NOT_REQUIRED_FOR_STAGE")
            if not self._policy.allows(safe["caller_role"], effective_stage, valid_name):
                reasons.append("ROLE_DENIED")

        if reasons:
            return self._finish(DECISION_REJECTED, tuple(dict.fromkeys(reasons)), safe, None)

        # 5. Read-only idempotency & conflict check via wf_deliverables.
        try:
            existing_resp = self._backend.wf_deliverables(valid_pid, stage=effective_stage)
        except Exception:
            return self._finish(DECISION_REJECTED, ("BACKEND_READ_ERROR",), safe, None)
        if _is_error_envelope(existing_resp) or not isinstance(existing_resp, Mapping):
            return self._finish(DECISION_REJECTED, ("BACKEND_READ_ERROR",), safe, None)
        if any(
            k in existing_resp and existing_resp.get(k) is not False
            for k in ("truncated", "has_more", "incomplete")
        ):
            return self._finish(DECISION_REJECTED, ("BACKEND_READ_ERROR",), safe, None)
        if "project_id" in existing_resp and existing_resp.get("project_id") != valid_pid:
            return self._finish(DECISION_REJECTED, ("BACKEND_READ_ERROR",), safe, None)
        existing_items = existing_resp.get("items")
        if not isinstance(existing_items, list) or not all(isinstance(i, Mapping) for i in existing_items):
            return self._finish(DECISION_REJECTED, ("BACKEND_READ_ERROR",), safe, None)

        matching: list[Mapping[str, Any]] = []
        for item in existing_items:
            if _is_error_envelope(item):
                return self._finish(DECISION_REJECTED, ("BACKEND_READ_ERROR",), safe, None)
            if "project_id" in item and item.get("project_id") != valid_pid:
                return self._finish(DECISION_REJECTED, ("BACKEND_READ_ERROR",), safe, None)
            if "stage" in item and item.get("stage") is not None:
                item_stage = item.get("stage")
                if not isinstance(item_stage, str) or item_stage not in WORKFLOW_STAGE_SET:
                    return self._finish(DECISION_REJECTED, ("BACKEND_READ_ERROR",), safe, None)
                stage_matches = item_stage == effective_stage
            else:
                stage_matches = True
            if item.get("name") == valid_name and stage_matches:
                matching.append(item)

        duplicate_id: str | None = None
        has_matching_ready = False
        for item in matching:
            st = item.get("status")
            if st not in (FIXED_STATUS, "waived"):
                return self._finish(DECISION_REJECTED, ("BACKEND_READ_ERROR",), safe, None)
            if st == "waived":
                return self._finish(DECISION_REJECTED, ("PRIOR_WAIVER_REQUIRES_REVIEW",), safe, None)
            raw_existing_path = item.get("path")
            if raw_existing_path is not None and not isinstance(raw_existing_path, str):
                return self._finish(DECISION_REJECTED, ("BACKEND_READ_ERROR",), safe, None)
            norm_existing_path = raw_existing_path if raw_existing_path != "" else None
            if norm_existing_path != valid_path:
                return self._finish(DECISION_REJECTED, ("DELIVERABLE_ALREADY_READY_CONFLICT",), safe, None)
            item_id = _extract_valid_deliverable_id(item)
            if item_id is None:
                return self._finish(DECISION_REJECTED, ("BACKEND_READ_ERROR",), safe, None)
            if duplicate_id is not None and duplicate_id != item_id:
                return self._finish(DECISION_REJECTED, ("BACKEND_READ_ERROR",), safe, None)
            duplicate_id = item_id
            has_matching_ready = True

        if has_matching_ready:
            assert duplicate_id is not None
            return self._finish(DECISION_DUPLICATE, (), safe, duplicate_id)

        # 6. Downstream atomic write via wf_deliverable_add with server-fixed status='ready' and injected identity.
        downstream_args: dict[str, str] = {
            "project_id": valid_pid,
            "name": valid_name,
            "role": safe["caller_role"],
            "actor": safe["caller_actor_id"],
            "status": FIXED_STATUS,
            "stage": effective_stage,
        }
        if valid_path is not None:
            downstream_args["path"] = valid_path
        if valid_note is not None:
            downstream_args["note"] = valid_note

        try:
            write_resp = self._backend.wf_deliverable_add(downstream_args)
        except Exception:
            return self._finish(DECISION_MANUAL_REVIEW, ("BACKEND_WRITE_UNCERTAIN",), safe, None)

        if not isinstance(write_resp, Mapping):
            return self._finish(DECISION_MANUAL_REVIEW, ("BACKEND_WRITE_UNCERTAIN",), safe, None)

        has_outcome = "outcome" in write_resp
        outcome = write_resp.get("outcome")
        has_committed = "committed" in write_resp
        committed = write_resp.get("committed")

        # Only explicit pre-commit refusal (`ok is False` AND `committed is False`) maps to REJECTED.
        if write_resp.get("ok") is False and committed is False:
            if isinstance(outcome, str) and outcome in _ATOMIC_PRECOMMIT_REJECTION_OUTCOMES:
                return self._finish(DECISION_REJECTED, (outcome,), safe, None)
            return self._finish(DECISION_REJECTED, ("BACKEND_WRITE_ERROR",), safe, None)

        if _is_error_envelope(write_resp) or write_resp.get("ok") is not True:
            return self._finish(DECISION_MANUAL_REVIEW, ("BACKEND_WRITE_UNCERTAIN",), safe, None)

        # If `committed` appears on an `ok=True` receipt, it MUST be strict boolean True.
        if has_committed and committed is not True:
            return self._finish(DECISION_MANUAL_REVIEW, ("BACKEND_WRITE_UNCERTAIN",), safe, None)

        if (
            write_resp.get("status") != FIXED_STATUS
            or ("project_id" in write_resp and write_resp.get("project_id") != valid_pid)
            or ("stage" in write_resp and write_resp.get("stage") != effective_stage)
            or ("name" in write_resp and write_resp.get("name") != valid_name)
        ):
            return self._finish(DECISION_MANUAL_REVIEW, ("BACKEND_WRITE_UNCERTAIN",), safe, None)

        if "path" in write_resp:
            raw_resp_path = write_resp.get("path")
            if raw_resp_path is not None and not isinstance(raw_resp_path, str):
                return self._finish(DECISION_MANUAL_REVIEW, ("BACKEND_WRITE_UNCERTAIN",), safe, None)
            norm_resp_path = raw_resp_path if raw_resp_path not in (None, "") else None
            if norm_resp_path != valid_path:
                return self._finish(DECISION_MANUAL_REVIEW, ("BACKEND_WRITE_UNCERTAIN",), safe, None)

        deliverable_id = write_resp.get("deliverable_id")
        if not _is_valid_deliverable_id(deliverable_id):
            return self._finish(DECISION_MANUAL_REVIEW, ("BACKEND_WRITE_UNCERTAIN",), safe, None)

        if not has_outcome:
            return self._finish(DECISION_ACCEPTED, (), safe, deliverable_id)
        if outcome == DECISION_DUPLICATE:
            return self._finish(DECISION_DUPLICATE, (), safe, deliverable_id)
        if outcome == DECISION_ACCEPTED:
            return self._finish(DECISION_ACCEPTED, (), safe, deliverable_id)

        return self._finish(DECISION_MANUAL_REVIEW, ("BACKEND_WRITE_UNCERTAIN",), safe, None)

    def _finish(
        self,
        decision: str,
        reasons: tuple[str, ...],
        safe: Mapping[str, Any],
        deliverable_id: str | None,
    ) -> WorkflowRegistrationResult:
        forced_status = FIXED_STATUS if decision in (DECISION_ACCEPTED, DECISION_DUPLICATE) else None
        with self._audit_lock:
            seq = len(self._audit)
            prev = self._audit[-1].event_hash if self._audit else GENESIS_HASH
            fields_ = {
                "seq": seq,
                "as_of": self._as_of.isoformat(),
                "contract_id": CONTRACT_ID,
                "tool_name": CANDIDATE_READY_TOOL_NAME,
                "decision": decision,
                "reasons": list(reasons),
                "project_id": safe.get("project_id"),
                "stage": safe.get("stage"),
                "deliverable_name": safe.get("deliverable_name"),
                "caller_role": safe.get("caller_role"),
                "caller_actor_id": safe.get("caller_actor_id"),
                "caller_auth_binding": safe.get("caller_auth_binding"),
                "forced_status": forced_status,
                "deliverable_id": deliverable_id,
                "policy_confirmed": self._policy.confirmed,
                "prev_hash": prev,
            }
            event_hash = _event_digest(fields_)
            self._audit.append(WorkflowAuditEvent(**{**fields_, "reasons": tuple(reasons)}, event_hash=event_hash))
            self._audit_anchor = WorkflowAuditAnchor(count=seq + 1, head_hash=event_hash)
        return WorkflowRegistrationResult(
            decision=decision,
            reasons=reasons,
            deliverable_id=deliverable_id,
            project_id=safe.get("project_id"),
            stage=safe.get("stage"),
            name=safe.get("deliverable_name"),
            status=forced_status,
            audit_seq=seq,
        )
