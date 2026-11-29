# C-DELIVERABLE-001｜工作流交付物登记候选契约（Track 1A 第一批）

- 契约编号：`C-DELIVERABLE-001`
- 版本：`v0.1-candidate`（纯离线候选契约，非生产已核验协议）
- 域边界：仅限 `COMPANY` 业务域（`D3 项目交付域` / `D4 技术服务域` 工作流交付物登记，对应 [FNOS 整改规划](../docs/FNOS_REMEDIATION_PLAN.md) Track 1A）
- 候选实现：[`deliverable_registry.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/deliverable_registry.py) · 合成回归 [`test_deliverable_registry.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/tests/test_deliverable_registry.py)（`DR#01–20`）
- 现场 MCP 工具名占位：`PENDING_LIVE_WORKFLOW_MCP_TOOL_NAME`（未从授权 FNOS 工作流 MCP 源码确认前，严禁臆造真实工具名）
- 生产核验状态：`PENDING`（`CONTRACT_REFERENCES.yaml` 中 `enabled: false`；真实工作流交付物目录、角色授权矩阵 `DEC-06` 与权威插件源码待确认）

---

## 1. 边界与硬性护栏

1. **仅限 `SYNTHETIC_OFFLINE`**：当前未获任何线上写入授权，非 `ExecutionMode.SYNTHETIC_OFFLINE` 模式或非离线 `DeliveryLedger` 一律抛出 `ExecutionModeError` 拒收。
2. **默认全拒绝角色门禁（`DEC-06`）**：通过 `RolePolicy` 注入角色权限矩阵；默认实例为 `RolePolicy.deny_all()`。真实角色矩阵未获业务确认前，仅允许在离线测试中显式传入标记为 `confirmed=False` 的合成候选策略。
3. **豁免严格隔离（待 `DEC-03`）**：任何以 `waiver` 开头的字段（不区分大小写）均在入口直接拒收并返回 `WAIVER_PENDING_DEC_03`（“豁免待 DEC-03”），严禁通过登记入口变相跳过交付物检查。
4. **仅登记引用与摘要，不存放文件内容**：`artifact_ref` 必须采用受控逻辑引用 `synthetic://<namespace>/<path>`（禁止 `http(s)`、`file://`、本地路径、点段 `..`/`.` 与 IPv4 字面量），并强制提供 64 位小写十六进制 `artifact_sha256`。
5. **脱敏防篡改审计链**：无论 `ACCEPTED`、`DUPLICATE` 或 `REJECTED`，每次调用均追加一条 SHA-256 哈希链审计事件（`AuditEvent`），由 `verify_chain()` 校验序号连续性与链式摘要；审计事件仅记录经校验的受控元数据，**永不写入 `note` 自由文本或原始被拒字段**。
6. **历史在途项目兼容与标识**：属于 `legacy_grandfathered`（项目自身或关联交接单）的历史在途项目可正常登记交付物，但结果附带 `LEGACY_IN_FLIGHT_FLAGGED` 警告并在审计记录中置 `legacy_in_flight=True`；本入口不解除转正式维保前的合同签署门禁。

---

## 2. 逻辑字段定义（候选）

| 字段 | 必填性 | 格式与校验规则 | 失败原因码 | 生产状态 |
|---|---|---|---|---|
| `_fixture_marker` | 离线必填 | 固定等于 `COMPANY_OS_SYNTHETIC_ONLY_V0` | `SYNTHETIC_MARKER_MISSING` | 仅限离线 |
| `request_id` | 必填 | `^[A-Za-z0-9][A-Za-z0-9._:-]{7,63}$`；幂等键（同内容重放 → `DUPLICATE`，异内容复用 → 拒收） | `INVALID_REQUEST_ID` / `REQUEST_ID_CONFLICT` | `UNKNOWN` |
| `project_id` | 必填 | 必须存在于 `DeliveryLedger.deliveries` 中 | `UNKNOWN_PROJECT` | `UNKNOWN` |
| `delivery_stage` | 必填 | 规范阶段词表，且必须与项目当前 `delivery_stage` 一致 | `INVALID_STAGE` / `STAGE_MISMATCH` | `UNKNOWN` |
| `deliverable_type` | 必填 | 必须命中 `DeliverableRequirementCatalog` 中该阶段要求的交付物类型 | `DELIVERABLE_TYPE_NOT_REQUIRED` | `UNKNOWN` |
| `artifact_ref` | 必填 | 受控 `synthetic://<namespace>/<seg>...`，无主机/IP/本地路径/点段 | `INVALID_ARTIFACT_REF` | `UNKNOWN` |
| `artifact_sha256` | 必填 | 64 位小写十六进制 SHA-256 | `INVALID_ARTIFACT_SHA256` | `UNKNOWN` |
| `submitted_by_role` | 必填 | 规范匿名角色：`Sales Agent` / `Project Agent` / `Technical Agent`，且通过 `RolePolicy` | `UNKNOWN_ROLE` / `ROLE_DENIED` | 待 `DEC-06` |
| `submitted_on` | 必填 | 严格 `YYYY-MM-DD`，不得晚于 `as_of`，不得早于项目 `created_on` | `INVALID_SUBMITTED_ON` / `SUBMITTED_ON_IN_FUTURE` / `SUBMITTED_ON_BEFORE_PROJECT` | `UNKNOWN` |
| `note` | 可选 | 单行文本，≤ 200 字，禁止控制字符、邮箱、链接与长数字串（电话）；绝不落审计 | `INVALID_NOTE` / `NOTE_CONTAINS_CONTACT_OR_URL` | `UNKNOWN` |
| `waiver*`（禁止） | 禁用 | 任意以 `waiver` 开头的键直接拒收 | `WAIVER_PENDING_DEC_03` | 待 `DEC-03` |

---

## 3. 决策与幂等规则

- **`ACCEPTED`**：全部校验与角色门禁通过且 `(project_id, deliverable_type, artifact_sha256)` 首次登记，生成 `DLV-SYN-NNNNNN` 条目并写入审计链。
- **`DUPLICATE`**：
  - 同一 `request_id` 且完整请求字段一致、且仍通过当前校验 → 返回已有 `entry_id`；
  - 不同 `request_id` 但 `(project_id, deliverable_type, artifact_sha256)` 相同 → 幂等去重返回已有 `entry_id`。
- **`REJECTED`**：任一结构、契约、角色或豁免校验未通过，不修改登记表，但完整记录脱敏拒收审计事件。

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
  "submitted_by_role": "Project Agent",
  "submitted_on": "2026-11-20"
}
```
