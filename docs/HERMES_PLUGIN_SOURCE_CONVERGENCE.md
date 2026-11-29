# Hermes 插件来源收敛核查与 Track 1A 实施阻塞报告

> **输入基线**：`origin/ops/fnos-field-feedback` = `87001ac`（已合入 PR #17 业务守卫硬化与 PR #18 Track 0B 验收）。
> **核查范围**：本仓 `Xoone0/company-os` 全部受控源码 + 授权现场只读反馈（[`FNOS_FIELD_FEEDBACK.md`](FNOS_FIELD_FEEDBACK.md) 与 Codex 2026-11-28 脱敏现场同步）。
> **边界声明**：本任务**未触碰** FNOS 线上环境、未变更权限、未外发通知、未改动 Track 0B [`ops/fnos/cordys-mcp/`](../ops/fnos/cordys-mcp) 任何文件、未复制任何客户数据或秘密。

---

## 1. 源码与加载版本归属核查结论（存在权威源码阻塞）

### 1.1 已核实事实

1. **受控仓库中不存在 `companyos-integration` 与 Workflow MCP 源码**：
   - 在 `Xoone0/company-os` 仓库内（含 `projects/`、`ops/fnos/`、`provenance/`）均不存在 Hermes 本地插件 `companyos-integration` v0.1.0 或 `Workflow MCP` 的源码；仓库中仅在 PR #18 落地了 Track 0B 只读 `cordys-mcp` 源码（[`ops/fnos/cordys-mcp/server_cordys.py`](../ops/fnos/cordys-mcp/server_cordys.py)）。
   - 当前执行环境无法直连授权 FNOS 主机，无法直接读取插件代码或运行配置。
2. **FNOS 现场脱敏核对结果（Codex 2026-11-28 同步）**：
   - FNOS 上的 **工作区副本** 与 **Hermes 当前加载插件** 均**无 Git 工作树**（无 commit 历史可追溯）。
   - 两份副本共 16 个 `.py` 文件：**13 个字节一致**，仅 **3 个文件存在差异**：

| 序号 | 相对路径 | 现场已确认差异符号（脱敏） | 对应风险域 | 是否属于 Track 0B |
|---|---|---|---|---|
| 1 | `__init__.py` | 无函数体 AST 差异（**仍须核验模块顶层语句/导入/注释差异**，见第 2 节） | 插件入口 / 工具注册表 | 否 |
| 2 | `companyos/adapters/cordys.py` | `_call`、`_record`、`read`、`write` | CordysCRM 读写适配器与审计记录 | **否**（Track 0B 仅覆盖只读 `cordys-mcp`） |
| 3 | `companyos/api.py` | `_audit`、`_resource`、`companyos_audit_verify`、`companyos_status` | 审批/资源 API、审计链核验与状态查询 | 否 |

### 1.2 权威来源判定状态

- **当前结论：`BLOCKED_PENDING_FIELD_ADJUDICATION`（无法在无源码条件下单方裁定工作区或加载副本为权威来源）**。
- **双侧定位原则**：
  - **已加载插件副本** = **现网运行行为基线**（当前 Hermes 实际执行并持续产生 7 天成功记录的代码事实，作为行为对照基准）。
  - **工作区副本** = **未核验候选改动 / 或旧版残留**（在未比对具体语义差异前，不能假设工作区一定更新，也不能假设加载副本一定包含所有意图改动）。
- **受控归档目标**：比照 PR #18 的 [`ops/fnos/cordys-mcp/`](../ops/fnos/cordys-mcp) 先例，在授权 FNOS 侧完成逐文件裁决与脱敏/零秘密检查后，收敛为单一受控源码树 `ops/fnos/companyos-integration/`，补齐 [`PRODUCTION_READINESS.md`](PRODUCTION_READINESS.md) 清单 D1 的 `Git Commit → 文件 SHA-256 → 加载副本校验和` 映射，并冻结直接手改绑定挂载目录。

---

## 2. 三份差异文件的逐文件裁决规则（供授权 FNOS 现场复核）

为避免在仓内泄露源码正文、字符串字面量或端点，仓内已提供纯标准库只读清单工具 [`tools/plugin_drift_manifest.py`](../tools/plugin_drift_manifest.py)（合成单测 [`tests/test_plugin_drift_manifest.py`](../tests/test_plugin_drift_manifest.py)，`PDM#01–08`）。

### 2.1 在授权 FNOS 采集脱敏结构差异清单

由具有 FNOS 授权只读权限的 Codex 运行（输出仅含相对路径、SHA-256、行数、导入模块名、符号级 AST 哈希与 `<module>` 顶层语句 AST 哈希；**自动跳过敏感命名文件，不输出源码正文、字符串字面量与绝对路径**）：

```bash
python3 -B tools/plugin_drift_manifest.py \
  --left <FNOS_WORKSPACE_PLUGIN_DIR> \
  --right <FNOS_LOADED_PLUGIN_DIR> \
  --left-label workspace \
  --right-label loaded
```

> 注：若存在非 `.py` 配置文件（如插件清单或路径覆盖 JSON/YAML），须由现场人工脱敏核对键名与结构，严禁将端点 URL、凭证或真实客户字段带入仓库。

### 2.2 三份文件的权威来源判定准则

| 差异文件 | 先行清单检查项（来自 `plugin_drift_manifest.py`） | 现场行为核验基线 | 权威裁决规则 |
|---|---|---|---|
| **`__init__.py`** | 检查 `ast_equal`、`module_level_changed`（`<module>` 哈希）与 `imports_only_left/right` | 确认是否存在顶层工具注册表、导出常量、`__version__` 或工具 `__doc__` 变更（注：docstring 会改变 `ast_equal`，且可能影响 MCP/Hermes 工具说明） | 若 `ast_equal == true`（仅空白/注释差异），直接以**已加载副本**为准。若 `module_level_changed == true`，核对哪一侧注册清单与现网 Hermes 工具加载结果一致，再据此决定合并方向。 |
| **`companyos/adapters/cordys.py`**<br>（`_call`、`_record`、`read`、`write`） | 检查 4 个符号的 AST 差异及导入差异；确认是否有新增/删除符号 | 对照仓库 [`CordysCRMAdapter`](../projects/P05-company-business-os/modules/cordyscrm-integration/adapters/crm_adapter.py) 与 [`approval_guard.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/approval_guard.py)（`AG#01–07`）：<br>1. `read` / `_call`：客户详情路由是否保持路径参数 `GET /account/get/{id}`（现场反馈已证实加载插件配置覆盖如此）、错误处理是否 Fail-Closed；<br>2. `write`：更新路径是否强制绑定目标客户 `id == target_customer_id`，新建路径是否要求完整分页查重；<br>3. `_record`：读写审计落盘是否完整且不记录秘密。 | 以**已加载副本**为线上行为基线；仅当工作区副本明确修补了上述守卫缺陷或日志/重试问题、且经现场离线单测复核后，才将对应改动按 commit 合并至受控源码。**禁止未复核直接用工作区覆盖加载副本。** |
| **`companyos/api.py`**<br>（`_audit`、`_resource`、`companyos_audit_verify`、`companyos_status`） | 检查 4 个符号的 AST 差异及导入差异 | 对照 [`approval_guard.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/approval_guard.py)（`AG#01–07`）与 [`deliverable_registry.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/deliverable_registry.py)（`verify_chain`）：<br>1. `_audit` 与 `companyos_audit_verify`：审计哈希链是否校验序号连续性、前序哈希与防篡改完整性；<br>2. `_resource`：资源定位/权限边界是否做路径与标识合法性校验；<br>3. `companyos_status`：状态输出是否已脱敏、不含凭证或客户明细。 | 以**已加载副本**为当前运行基线；对比工作区差异若涉及审计链核验更严或脱敏修复，须提供脱敏行为差异说明后按独立 PR 合入，绝不盲目覆盖。 |

---

## 3. Track 1A 交付物登记入口：第一批仓内已落地与建议白名单差异

### 3.1 第一批已落地的受控离线资产

在尚未获得真实 Workflow MCP 源码与生产角色矩阵前，本仓已先收敛最小可复核的工具契约、角色门禁、防篡改审计与合成回归：

- **候选契约**：[`contracts/C-DELIVERABLE-001.md`](../contracts/C-DELIVERABLE-001.md)（已在 [`CONTRACT_REFERENCES.yaml`](../CONTRACT_REFERENCES.yaml) 登记且强制 `enabled: false`、`evidence_status: PENDING`）。
- **离线参考实现**：[`deliverable_registry.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/deliverable_registry.py)
  - 仅接受 `ExecutionMode.SYNTHETIC_OFFLINE`（零网络导入、无外部写通道）；
  - `RolePolicy` 默认**全拒绝**（`RolePolicy.deny_all()`），生产矩阵明确挂钩 **`DEC-06`**；
  - 任何 `waiver*` 字段一律拒收并返回 `WAIVER_PENDING_DEC_03`（豁免仅做方案，等 **`DEC-03`**）；
  - 幂等键 `request_id`（同内容重放 → `DUPLICATE`，异内容复用 → `REQUEST_ID_CONFLICT`）+ 内容去重 `(project_id, deliverable_type, artifact_sha256)`；
  - 受控 `synthetic://` 引用 + 64 位 SHA-256（拒绝主机、IPv4、本地路径与点段）+ 备注拒绝联系方式/链接且绝不进入审计；
  - 历史在途项目（含关联历史交接单）允许登记交付物但强制标记 `LEGACY_IN_FLIGHT_FLAGGED` 与 `legacy_in_flight=True`；
  - 全量操作（含拒收与重复）写入 SHA-256 哈希链审计日志，提供 `verify_chain()` 防篡改校验。
- **合成夹具与回归**：[`deliverable_catalog.json`](../tests/fixtures/maintenance/deliverable_catalog.json) 与 [`test_deliverable_registry.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/tests/test_deliverable_registry.py)（`DR#01–20`）。

### 3.2 建议的 Hermes 工作流 MCP 白名单变更草案（未部署，待解阻塞）

> **原则**：第一批仅规划新增**交付物登记**工具；**受控豁免工具保持排除在白名单之外**，待 `DEC-03` 落定后另行评审。以下工具名使用显式占位符，**禁止在未核对现场 Workflow MCP 源码前臆造真实工具名**。

```diff
 workflow_mcp_allowlist:
   # 既有已放行工具（立项与阶段推进，保持不变）
   - <existing_project_create_tool>
   - <existing_stage_advance_tool>
+  # Track 1A 第一批待放行（须先完成 B1–B4 解阻塞并替换为真实已核验工具名）
+  - PENDING_LIVE_WORKFLOW_MCP_TOOL_NAME
   # 明确排除（待 DEC-03 确认角色与审批条件后再单独评审）
   # - PENDING_WAIVER_TOOL_EXCLUDED_UNTIL_DEC_03
```

---

## 4. 具体阻塞项与剩余待决事项

### 4.1 实施阻塞项（Blockers）

| 阻塞编号 | 类别 | 具体阻塞说明 | 解阻塞所需输入（脱敏） |
|---|---|---|---|
| **B1** | 权威源码缺失 | `companyos-integration` v0.1.0 两份本地副本均无 Git 工作树，且仓内无源码；`__init__.py`、`companyos/adapters/cordys.py`、`companyos/api.py` 三处差异尚未裁定权威版本。 | 在授权 FNOS 运行 `tools/plugin_drift_manifest.py --left <workspace> --right <loaded>`，并按第 2.2 节给出 3 份文件的脱敏语义差异与权威选择，经审批后归档至 `ops/fnos/companyos-integration/`。 |
| **B2** | 真实工具名与接口未知 | `Workflow MCP` 服务源码未入仓，交付物登记的真实工具名（当前占位 `PENDING_LIVE_WORKFLOW_MCP_TOOL_NAME`）与真实入参/响应字段 `UNKNOWN`。 | 在授权 FNOS 导出脱敏后的 `Workflow MCP` 工具名、入参 schema 与白名单配置键名。 |
| **B3** | 交付物目录未知 | 现网工作流服务各阶段要求的真实交付物类型词表 `UNKNOWN`（当前仅用合成夹具 `deliverable_catalog.json`）。 | 导出脱敏后的 `stage -> required_deliverable_types` 枚举清单。 |
| **B4** | 权限决策缺失（`DEC-06`） | 哪些匿名角色（`Project Agent` / `Technical Agent` / `Sales Agent`）可登记哪类交付物、是否允许跨角色代登记尚未获业务方确认（默认全拒绝）。 | 业务方签字确认 `DEC-06` 角色授权矩阵。 |

### 4.2 冻结边界与剩余业务决策（`DEC-01` – `DEC-06`）

- **`DEC-01` / `DEC-02`**（Phase 0A，保持冻结）：技术通知消费归属、目标技术群/通道，以及 33 条存量积压的摘要/补发处置策略。未落定前不部署、不外发、不清理队列。
- **`DEC-03`**（Phase 1A 豁免，仅方案）：受控豁免工具的允许操作角色、审批链与强制 `waiver_reason` 规则。
- **`DEC-04`**（Phase 1B）：历史无合同在途项目的切分日 `legacy_cutover_date` 与补录截止要求。
- **`DEC-05`**（Phase 3）：正式售后 SLA 口径与 P08 权利负责人。
- **`DEC-06`**（**新增，Phase 1A 交付物登记**）：交付物登记入口的角色授权矩阵（角色 × 阶段 × 交付物类型）及文件引用存储命名空间约定。
