# C-DELIVERABLE-001｜工作流交付物登记候选契约（Track 1A 第一批）

- 契约编号：`C-DELIVERABLE-001`
- 版本：`v0.1-candidate`（纯离线候选契约，非生产已核验协议）
- 域边界：仅限 `COMPANY` 业务域（`D3 项目交付域` / `D4 技术服务域` 工作流交付物登记，对应 [FNOS 整改规划](../docs/FNOS_REMEDIATION_PLAN.md) Track 1A）
- 候选实现：
  - 领域核心：[`deliverable_registry.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/deliverable_registry.py) · 回归 [`test_deliverable_registry.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/tests/test_deliverable_registry.py)（`DR#01–25`）
  - Workflow MCP 候选 ready-only 入口：[`workflow_ready_entry.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/workflow_ready_entry.py)（`wf_deliverable_register_ready`）· 回归 [`test_workflow_ready_entry.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/tests/test_workflow_ready_entry.py)（`WRE#01–30`）
- **现场工具安全核验结论**：现网 Workflow MCP 既有工具 `wf_deliverable_add` 全部入参为 `string`，必填 `project_id`/`name`/`role`，可选 `path`/`note`/`status`/`stage`/`actor`，**同时接受 `status=ready` 与 `status=waived`**，且 `role` 与 `actor` 均为旧工具的客户端输入（当前仅确认服务级 Bearer，后端如何绑定实际用户/角色尚未核实）。**白名单校验始终永久排除混合写工具 `wf_deliverable_add`（即使未来 `DEC-03` 落定也仅开放独立豁免入口，永不放行 `wf_deliverable_add`）**。Track 1A 须提供独立 ready-only 入口（候选名 `wf_deliverable_register_ready`），由服务端注入已验证调用者上下文（缺失或仅服务级 Bearer 时拒收）并固定 `status="ready"`。
- 生产核验状态：`PENDING`（`CONTRACT_REFERENCES.yaml` 中 `enabled: false`；Workflow MCP 工具签名、10 阶段顺序与 4 角色词表已在现场核实，后端用户/角色绑定、各阶段必交物目录、真实服务挂接与 `DEC-06` 角色矩阵仍待验证）

---

## 1. 边界与硬性护栏

1. **仅限 `SYNTHETIC_OFFLINE`**：当前未获任何线上写入授权；非 `ExecutionMode.SYNTHETIC_OFFLINE` 模式、非离线 `DeliveryLedger`/后端、非合成目录以及声明 `confirmed=True` 的策略一律抛出 `ExecutionModeError` 拒收。
2. **服务端已验证调用者身份 + 默认全拒绝角色门禁（`DEC-06`）**：
   - 角色门禁仅依据服务端已验证的调用者上下文（领域层 `verified_caller_role` / Workflow MCP 入口层 `VerifiedCallerContext`）评估，**绝不信任载荷自报角色或仅服务级 Bearer**；缺失或非规范调用者身份直接拒收。
   - 在领域层 `deliverable_registry.py` 中若请求载荷包含 `submitted_by_role` 键（含显式 `null`），均按已提供的角色字段校验（`UNKNOWN_ROLE` / `CALLER_ROLE_MISMATCH`）；在 Workflow MCP 候选入口 `workflow_ready_entry.py` 中直接**禁止客户端传入 `role` 与 `actor`**（`CLIENT_IDENTITY_FIELD_FORBIDDEN`），由服务端注入后下传。
   - 角色策略默认全拒绝（`deny_all()`）；`DEC-06` 落定前仅允许在离线测试中显式传入 `confirmed=False` 的合成候选策略。
3. **服务端固定 `status="ready"`，豁免严格隔离（待 `DEC-03`）**：
   - 登记成功条目由服务端固定写入 `status="ready"`，不接受客户端传入 `status` 字段：传入 `status="waived"`（不区分大小写）一律按 `WAIVER_PENDING_DEC_03` 拒收；传入其他任意 `status`（含 `status="ready"`）按 `STATUS_SERVER_FIXED` 拒收。
   - 任何以 `waiver` 开头的字段（不区分大小写）均直接拒收并返回 `WAIVER_PENDING_DEC_03`。
   - 白名单守卫 `validate_allowlist_safety()` **始终拒绝 `wf_deliverable_add`**（不区分大小写，返回 `LEGACY_UNSAFE_TOOL_FORBIDDEN`）；`dec03_waiver_authorized=True` 仅用于放行未来的独立豁免工具。
4. **完整字符串匹配（`fullmatch`）**：`request_id`、`project_id`、`name`、`artifact_ref`/`path`、`artifact_sha256`、`actor_id` 及目录/策略词表项全部使用完整字符串匹配，严格拒绝尾部换行符 `\n`。
5. **仅登记引用与摘要，不存放文件内容**：`artifact_ref` / `path` 必须采用受控逻辑引用 `synthetic://<namespace>/<path>`（禁止 `http(s)`、`file://`、本地路径、点段 `..`/`.` 与 IPv4 字面量）。
6. **脱敏防篡改审计链与可信末端锚点保证范围**：
   - 无论 `ACCEPTED`、`DUPLICATE`、`REJECTED` 或 `MANUAL_REVIEW`，每次调用均在锁保护下追加一条 SHA-256 哈希链审计事件并同步更新独立末端锚点 `WorkflowAuditAnchor(count, head_hash)`，**永不写入 `note` 自由文本、`path`、原始异常文本或原始被拒字段**。
   - 校验保证范围：`verify_workflow_audit_chain(events)` 无外部锚点时校验**内部前缀完整性**（`seq` 从 0 连续、`prev_hash` 自 `GENESIS_HASH` 链式衔接与每条摘要，可发现中间篡改、乱序、头部伪造与头部截断，**不能单独发现尾部截断或全量清空**）；传入独立可信末端锚点 `expected_anchor=WorkflowAuditAnchor(count, head_hash)` 时，可进一步检测**尾部截断、全量清空、尾部伪造分叉与多余追加**。生产挂接时锚点须独立持久化于可变日志文件之外。
7. **历史在途项目兼容与标识**：属于 `legacy_grandfathered`（项目自身或关联交接单）的历史在途项目可正常登记交付物，但结果附带 `LEGACY_IN_FLIGHT_FLAGGED` 警告并在审计记录中置 `legacy_in_flight=True`；本入口不解除转正式维保前的合同签署门禁。

---

## 2. 领域层逻辑字段定义（`deliverable_registry.py`，候选）

| 字段 / 上下文 | 必填性 | 格式与校验规则 | 失败原因码 | 生产状态 |
|---|---|---|---|---|
| `verified_caller_role`（服务端上下文） | 服务端必填 | 由服务端鉴权层注入的规范匿名角色：`Sales Agent` / `Project Agent` / `Technical Agent`，且通过 `RolePolicy` | `UNVERIFIED_CALLER_IDENTITY` / `ROLE_DENIED` | 待 `DEC-06` |
| `_fixture_marker` | 离线必填 | 固定等于 `COMPANY_OS_SYNTHETIC_ONLY_V0` | `SYNTHETIC_MARKER_MISSING` | 仅限离线 |
| `request_id` | 必填 | `fullmatch` `[A-Za-z0-9][A-Za-z0-9._:-]{7,63}`；幂等键（同内容同调用者重放 → `DUPLICATE`，异内容或异调用者复用 → 拒收） | `INVALID_REQUEST_ID` / `REQUEST_ID_CONFLICT` | `UNKNOWN` |
| `project_id` | 必填 | 必须存在于 `DeliveryLedger.deliveries` 中 | `UNKNOWN_PROJECT` | 现场 `wf_project_get` 已核实 |
| `delivery_stage` | 必填 | 规范阶段词表，且必须与项目当前 `delivery_stage` 一致 | `INVALID_STAGE` / `STAGE_MISMATCH` | 现场 10 阶段已核实（见第 5 节） |
| `deliverable_type` | 必填 | 必须命中 `DeliverableRequirementCatalog` 中该阶段要求的交付物类型 | `DELIVERABLE_TYPE_NOT_REQUIRED` | 待确认必交物目录 |
| `artifact_ref` | 必填 | `fullmatch` 受控 `synthetic://<namespace>/<seg>...`，无主机/IP/本地路径/点段 | `INVALID_ARTIFACT_REF` | 对应 `path`（可选 string） |
| `artifact_sha256` | 必填 | `fullmatch` 64 位小写十六进制 SHA-256（拒绝尾部换行） | `INVALID_ARTIFACT_SHA256` | `UNKNOWN` |
| `submitted_on` | 必填 | 严格 `YYYY-MM-DD`，不得晚于 `as_of`，不得早于项目 `created_on` | `INVALID_SUBMITTED_ON` / `SUBMITTED_ON_IN_FUTURE` / `SUBMITTED_ON_BEFORE_PROJECT` | `UNKNOWN` |
| `submitted_by_role` | 可选 | 若提供（含显式 `null`）则必须为规范匿名角色且等于 `verified_caller_role` | `UNKNOWN_ROLE` / `CALLER_ROLE_MISMATCH` | 服务端不依赖自报 |
| `note` | 可选 | 单行文本，≤ 200 字，禁止控制字符、邮箱、链接与长数字串（电话）；绝不落审计 | `INVALID_NOTE` / `NOTE_CONTAINS_CONTACT_OR_URL` | 对应 `note`（可选 string） |
| `status`（禁止客户端传入） | 禁用 | 服务端固定为 `ready`；传入 `waived` → `WAIVER_PENDING_DEC_03`，其余值 → `STATUS_SERVER_FIXED` | `WAIVER_PENDING_DEC_03` / `STATUS_SERVER_FIXED` | 须由服务端固定 |
| `waiver*`（禁止） | 禁用 | 任意以 `waiver` 开头的键直接拒收 | `WAIVER_PENDING_DEC_03` | 待 `DEC-03` |

---

## 3. 决策与幂等规则

- **`ACCEPTED`**：全部校验、服务端调用者身份、角色门禁与后端原子阶段/唯一性校验通过且首次登记，生成 `status="ready"` 条目并写入审计链。
- **`DUPLICATE`**：
  - `deliverable_registry.py`：同一 `request_id` 同调用者同内容重放，或不同 `request_id` 但 `(project_id, deliverable_type, artifact_sha256)` 相同 → 返回已有 `entry_id`；
  - `workflow_ready_entry.py`：只读 `wf_deliverables(project_id, stage)` 命中或并发写入时由后端原子唯一约束命中同 `(project_id, stage, name)` 且 `status="ready"`、`path` 一致记录 → 返回 `DUPLICATE` 与既有 `deliverable_id`，并发同键严格只写一次（若 `path` 冲突 → `DELIVERABLE_ALREADY_READY_CONFLICT`；若存在既有 `waived` → `PRIOR_WAIVER_REQUIRES_REVIEW`）。
- **`REJECTED`**：任一结构、契约、服务端身份、角色、客户端 `status`/`role`/`actor`、豁免校验未通过，或只读查询返回失败信封/截断标记/异常，或后端返回显式提交前拒收（`ok=False` 且 `committed=False`）→ 不写入、不修改状态并记录脱敏拒收审计事件（审计 `forced_status=None`）。
- **`MANUAL_REVIEW`**（仅写结果不确定路径）：下游 `wf_deliverable_add` 抛出异常、返回畸形/残缺/字段不匹配响应或返回缺少显式 `committed=False` 证明的错误信封时 → 返回 `MANUAL_REVIEW`（`BACKEND_WRITE_UNCERTAIN`）并落审计，**严禁自动盲目重试**，须先以只读 `wf_deliverables` 对账。

---

## 4. 全合成样例（`COMPANY_OS_SYNTHETIC_ONLY_V0`）

```json
{
  "_fixture_marker": "COMPANY_OS_SYNTHETIC_ONLY_V0",
  "request_id": "REQ-SYN-0001",
  "project_id": "PRJ-SYN-A",
  "delivery_stage": "in_construction",
  "deliverable_type": "construction_log",
  "artifact_ref": "synthetic://d3/PRJ-SYN-A/construction_log.pdf",
  "artifact_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "submitted_on": "2026-11-20"
}
```
> 调用时由服务端鉴权层独立传入 `verified_caller_role="Project Agent"`；载荷不包含 `status`，条目落库固定为 `status="ready"`。

---

## 5. 现场已核实 Workflow MCP 接口与候选 ready-only 入口（`workflow_ready_entry.py`）

> 现场接口原始核验摘录见 [Workflow MCP 现场接口摘录](../docs/WORKFLOW_MCP_INTERFACE.md)（PR #20 `0bdb4f8`）。

- **已核实既有工具**：
  - `wf_deliverable_add`（**永久排除在白名单外**）：全 `string` 入参，必填 `project_id`、`name`、`role`，可选 `path`、`note`、`status`（`ready`/`waived`）、`stage`、`actor`。
  - `wf_deliverables`（只读）：必填 `project_id`，可选 `stage`。
  - `wf_project_get`（只读）：必填 `project_id`。
  - `wf_capabilities`（只读）：无参数。
- **已核实 10 阶段顺序**：`signed` → `contract_check` → `project_created` → `handoff` → `planning` → `dispatched` → `executing` → `writeback` → `acceptance` → `closed`（终态 `closed` 禁止登记）。
- **已核实 4 角色词表**：`sales`、`project`、`technical`、`boss`（默认全拒绝，授权矩阵待 `DEC-06`）。
- **候选 ready-only 入口（`wf_deliverable_register_ready`）与离线后端原子契约**：
  - 客户端入参均为 `string`：必填 `project_id`、`name`，可选 `stage`、`path`、`note`（显式 `null` 一律拒收）；禁止传入 `status`、`role`、`actor`、`waiver*`；
  - 服务端通过 `VerifiedCallerContext(actor_id, role, auth_binding)` 注入已验证身份，明确拒收缺失上下文或仅 `service_bearer_only` 绑定；
  - 只读 `wf_project_get` / `wf_deliverables` 遇任一失败信封（`ok!=True`、`success!=True`、`isError/is_error!=False`、错误 `status`、非 OK `code`、`error*`、`truncated`/`has_more`/`incomplete`、条目错误）或抛出异常时，立即结构化返回 `REJECTED`（`BACKEND_READ_ERROR`）、记审计并阻断写入；
  - 下游 `WorkflowBackend.wf_deliverable_add` 契约及 `SyntheticWorkflowBackend` 在单把互斥锁内原子复核项目存在性、非 `closed` 当前阶段一致性与 `(project_id, stage, name)` 唯一性（并发同键严格只写一次，其余返回 `DUPLICATE`；阶段变更或路径冲突/既有豁免在提交前以 `ok=False, committed=False` 原子拒收）；
  - 下游写入抛出异常或返回无法证明 `committed=False` 的歧义/错误响应时，结构化返回 `MANUAL_REVIEW`（`BACKEND_WRITE_UNCERTAIN`）并记审计，不自动盲重试。
