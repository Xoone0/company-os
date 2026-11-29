# C-DELIVERABLE-001｜工作流交付物登记候选契约（Track 1A 第一批）

- 契约编号：`C-DELIVERABLE-001`
- 版本：`v0.1-candidate`（纯离线候选契约，非生产已核验协议）
- 域边界：仅限 `COMPANY` 业务域（`D3 项目交付域` / `D4 技术服务域` 工作流交付物登记，对应 [FNOS 整改规划](../docs/FNOS_REMEDIATION_PLAN.md) Track 1A）
- 候选实现：[`deliverable_registry.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/deliverable_registry.py) · 合成回归 [`test_deliverable_registry.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/tests/test_deliverable_registry.py)（`DR#01–25`）
- **现场工具安全核验结论**：现网 Workflow MCP 既有工具 `wf_deliverable_add` **同时接受 `status=ready` 与 `status=waived`**，**禁止直接加入白名单**（会一并开放豁免能力）。Track 1A 须提供独立登记入口（占位 `PENDING_DEDICATED_READY_ONLY_TOOL_NAME`），由服务端固定 `status="ready"` 并按服务端已验证的调用者身份校验角色。
- 生产核验状态：`PENDING`（`CONTRACT_REFERENCES.yaml` 中 `enabled: false`；Workflow MCP 真实阶段词表已在现场复核，各阶段必交物目录、独立登记入口实现与角色授权矩阵 `DEC-06` 待确认）

---

## 1. 边界与硬性护栏

1. **仅限 `SYNTHETIC_OFFLINE`**：当前未获任何线上写入授权；非 `ExecutionMode.SYNTHETIC_OFFLINE` 模式、非离线 `DeliveryLedger`、非合成 `DeliverableRequirementCatalog` 以及声明 `confirmed=True` 的 `RolePolicy` 一律抛出 `ExecutionModeError` 拒收。
2. **服务端已验证调用者身份 + 默认全拒绝角色门禁（`DEC-06`）**：
   - 角色门禁仅依据服务端已验证的 `verified_caller_role` 评估，**绝不信任载荷自报角色**；缺失或非规范调用者身份直接拒收（`UNVERIFIED_CALLER_IDENTITY`）。
   - 若请求载荷包含 `submitted_by_role` 键（含显式 `null`），均按已提供的角色字段校验：非规范字符串或 `null` 返回 `UNKNOWN_ROLE`，与 `verified_caller_role` 不一致返回 `CALLER_ROLE_MISMATCH`。
   - `RolePolicy` 默认实例为 `RolePolicy.deny_all()`；`DEC-06` 落定前仅允许在离线测试中显式传入 `confirmed=False` 的合成候选策略。
3. **服务端固定 `status="ready"`，豁免严格隔离（待 `DEC-03`）**：
   - 登记成功条目由服务端固定写入 `status="ready"`，不接受客户端传入 `status` 字段：传入 `status="waived"`（不区分大小写）一律按 `WAIVER_PENDING_DEC_03` 拒收；传入其他任意 `status`（含 `status="ready"`）按 `STATUS_SERVER_FIXED` 拒收。
   - 任何以 `waiver` 开头的字段（不区分大小写）均直接拒收并返回 `WAIVER_PENDING_DEC_03`。
4. **完整字符串匹配（`fullmatch`）**：`request_id`、`artifact_ref`、`artifact_sha256` 及目录/策略词表项全部使用完整字符串匹配，严格拒绝尾部换行符 `\n`，防止绕过校验或分裂去重键。
5. **仅登记引用与摘要，不存放文件内容**：`artifact_ref` 必须采用受控逻辑引用 `synthetic://<namespace>/<path>`（禁止 `http(s)`、`file://`、本地路径、点段 `..`/`.` 与 IPv4 字面量），并强制提供 64 位小写十六进制 `artifact_sha256`。
6. **脱敏防篡改审计链**：无论 `ACCEPTED`、`DUPLICATE` 或 `REJECTED`，每次调用均追加一条 SHA-256 哈希链审计事件（`AuditEvent`），由 `verify_chain()` 校验序号连续性与链式摘要；拒收请求在校验失败后立即落审计并退出（不进入规范化序列化，确保含不可序列化/循环引用字段的畸形请求同样可靠落审计），审计事件仅记录经校验的受控元数据，**永不写入 `note` 自由文本或原始被拒字段**。
7. **历史在途项目兼容与标识**：属于 `legacy_grandfathered`（项目自身或关联交接单）的历史在途项目可正常登记交付物，但结果附带 `LEGACY_IN_FLIGHT_FLAGGED` 警告并在审计记录中置 `legacy_in_flight=True`；本入口不解除转正式维保前的合同签署门禁。

---

## 2. 逻辑字段定义（候选）

| 字段 / 上下文 | 必填性 | 格式与校验规则 | 失败原因码 | 生产状态 |
|---|---|---|---|---|
| `verified_caller_role`（服务端上下文） | 服务端必填 | 由服务端鉴权层注入的规范匿名角色：`Sales Agent` / `Project Agent` / `Technical Agent`，且通过 `RolePolicy` | `UNVERIFIED_CALLER_IDENTITY` / `ROLE_DENIED` | 待 `DEC-06` |
| `_fixture_marker` | 离线必填 | 固定等于 `COMPANY_OS_SYNTHETIC_ONLY_V0` | `SYNTHETIC_MARKER_MISSING` | 仅限离线 |
| `request_id` | 必填 | `fullmatch` `[A-Za-z0-9][A-Za-z0-9._:-]{7,63}`；幂等键（同内容同调用者重放 → `DUPLICATE`，异内容或异调用者复用 → 拒收） | `INVALID_REQUEST_ID` / `REQUEST_ID_CONFLICT` | `UNKNOWN` |
| `project_id` | 必填 | 必须存在于 `DeliveryLedger.deliveries` 中 | `UNKNOWN_PROJECT` | `UNKNOWN` |
| `delivery_stage` | 必填 | 规范阶段词表，且必须与项目当前 `delivery_stage` 一致 | `INVALID_STAGE` / `STAGE_MISMATCH` | 现场已核实真实词表，待映射 |
| `deliverable_type` | 必填 | 必须命中 `DeliverableRequirementCatalog` 中该阶段要求的交付物类型 | `DELIVERABLE_TYPE_NOT_REQUIRED` | 待确认必交物目录 |
| `artifact_ref` | 必填 | `fullmatch` 受控 `synthetic://<namespace>/<seg>...`，无主机/IP/本地路径/点段 | `INVALID_ARTIFACT_REF` | `UNKNOWN` |
| `artifact_sha256` | 必填 | `fullmatch` 64 位小写十六进制 SHA-256（拒绝尾部换行） | `INVALID_ARTIFACT_SHA256` | `UNKNOWN` |
| `submitted_on` | 必填 | 严格 `YYYY-MM-DD`，不得晚于 `as_of`，不得早于项目 `created_on` | `INVALID_SUBMITTED_ON` / `SUBMITTED_ON_IN_FUTURE` / `SUBMITTED_ON_BEFORE_PROJECT` | `UNKNOWN` |
| `submitted_by_role` | 可选 | 若提供则必须为规范匿名角色且等于 `verified_caller_role` | `UNKNOWN_ROLE` / `CALLER_ROLE_MISMATCH` | 服务端不依赖自报 |
| `note` | 可选 | 单行文本，≤ 200 字，禁止控制字符、邮箱、链接与长数字串（电话）；绝不落审计 | `INVALID_NOTE` / `NOTE_CONTAINS_CONTACT_OR_URL` | `UNKNOWN` |
| `status`（禁止客户端传入） | 禁用 | 服务端固定为 `ready`；传入 `waived` → `WAIVER_PENDING_DEC_03`，其余值 → `STATUS_SERVER_FIXED` | `WAIVER_PENDING_DEC_03` / `STATUS_SERVER_FIXED` | 须由服务端固定 |
| `waiver*`（禁止） | 禁用 | 任意以 `waiver` 开头的键直接拒收 | `WAIVER_PENDING_DEC_03` | 待 `DEC-03` |

---

## 3. 决策与幂等规则

- **`ACCEPTED`**：全部校验、服务端调用者身份与角色门禁通过且 `(project_id, deliverable_type, artifact_sha256)` 首次登记，生成 `status="ready"` 的 `DLV-SYN-NNNNNN` 条目并写入审计链。
- **`DUPLICATE`**：
  - 同一 `request_id`、同一 `verified_caller_role` 且完整请求字段一致、且仍通过当前校验 → 返回已有 `entry_id`；
  - 不同 `request_id` 但 `(project_id, deliverable_type, artifact_sha256)` 相同 → 幂等去重返回已有 `entry_id`。
- **`REJECTED`**：任一结构、契约、服务端身份、角色、客户端 `status` 或豁免校验未通过，不修改登记表，但完整记录脱敏拒收审计事件（审计 `status=None`）。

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
