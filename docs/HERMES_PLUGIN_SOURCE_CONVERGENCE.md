# Hermes 插件来源收敛核查与 Track 1A 实施阻塞报告

> **输入基线**：`origin/ops/fnos-field-feedback` = `87001ac`（已合入 PR #17 业务守卫硬化与 PR #18 Track 0B 验收）。
> **核查范围**：本仓 `Xoone0/company-os` 全部受控源码 + 授权现场只读反馈（[`FNOS_FIELD_FEEDBACK.md`](FNOS_FIELD_FEEDBACK.md)、Codex 2026-11-28 脱敏现场同步与 PR #19 现场复核反馈）。
> **边界声明**：本任务**未触碰** FNOS 线上环境、未变更权限、未外发通知、未改动 Track 0B [`ops/fnos/cordys-mcp/`](../ops/fnos/cordys-mcp) 任何文件、未复制任何客户数据或秘密。默认与技术档案的 MCP 白名单均维持现状。

---

## 2026-11-29 归档进度

以现网加载副本作为 Phase 2 回归基线，[源码与隔离验证记录](../ops/fnos/companyos-integration/README.md) 已合入 `ops/fnos-field-feedback`（PR #20，`0bdb4f8`，保留原始字节）；独立复核复现的 9 项旧插件边界单列至 Phase 2B 硬化。以下保留归档前的取证和裁决准则。Track 1A 的候选 ready-only 入口已对照 [Workflow MCP 现场接口摘录](WORKFLOW_MCP_INTERFACE.md) 落地合成回归。

## 1. 源码与加载版本归属核查结论（归档前）

### 1.1 已核实事实

1. **受控仓库中不存在 `companyos-integration` 与 Workflow MCP 源码**：
   - 在 `Xoone0/company-os` 仓库内（含 `projects/`、`ops/fnos/`、`provenance/`）均不存在 Hermes 本地插件 `companyos-integration` v0.1.0 或 `Workflow MCP` 的源码；仓库中仅在 PR #18 落地了 Track 0B 只读 `cordys-mcp` 源码（[`ops/fnos/cordys-mcp/server_cordys.py`](../ops/fnos/cordys-mcp/server_cordys.py)）。
   - 当前执行环境无法直连授权 FNOS 主机，无法直接读取插件代码或运行配置。
2. **FNOS 现场脱敏核对与取证结果（Codex 2026-11-28 同步及 PR #19 现场复核）**：
   - FNOS 上的 **工作区副本** 与 **Hermes 当前加载插件** 均**无 Git 工作树**（无 commit 历史可追溯）。
   - 两份副本共 16 个 `.py` 文件：**13 个字节一致**，仅 **3 个文件存在差异**（现场已完成 3 处差异取证，权威来源仍待裁决）：

| 序号 | 相对路径 | 现场已确认差异符号（脱敏） | 对应风险域 | 是否属于 Track 0B |
|---|---|---|---|---|
| 1 | `__init__.py` | 无函数体 AST 差异（仍须结合 `<module>` 顶层语句/导入/注释清单裁决） | 插件入口 / 工具注册表 | 否 |
| 2 | `companyos/adapters/cordys.py` | `_call`、`_record`、`read`、`write` | CordysCRM 读写适配器与审计记录 | **否**（Track 0B 仅覆盖只读 `cordys-mcp`） |
| 3 | `companyos/api.py` | `_audit`、`_resource`、`companyos_audit_verify`、`companyos_status` | 审批/资源 API、审计链核验与状态查询 | 否 |

### 1.2 权威来源判定状态

- **当前结论：`BLOCKED_PENDING_AUTHORITY_ADJUDICATION`（3 处差异已在现场取证，权威来源仍待正式裁决与归档）**。
- **双侧定位原则**：
  - **已加载插件副本** = **现网运行行为基线**（当前 Hermes 实际执行并持续产生 7 天成功记录的代码事实，作为行为对照基准）。
  - **工作区副本** = **未核验候选改动 / 或旧版残留**（在未完成正式裁决前，禁止直接覆盖已加载副本）。
- **受控归档目标**：比照 PR #18 的 [`ops/fnos/cordys-mcp/`](../ops/fnos/cordys-mcp) 先例，在授权 FNOS 侧完成逐文件裁决与脱敏/零秘密检查后，收敛为单一受控源码树 `ops/fnos/companyos-integration/`，补齐 [`PRODUCTION_READINESS.md`](PRODUCTION_READINESS.md) 清单 D1 的 `Git Commit → 文件 SHA-256 → 加载副本校验和` 映射，并冻结直接手改绑定挂载目录。

---

## 2. 三份差异文件的逐文件裁决规则（供授权 FNOS 现场复核）

为避免在仓内泄露源码正文、字符串字面量或端点，仓内已提供纯标准库只读清单工具 [`tools/plugin_drift_manifest.py`](../tools/plugin_drift_manifest.py)（合成单测 [`tests/test_plugin_drift_manifest.py`](../tests/test_plugin_drift_manifest.py)，`PDM#01–11`）。

### 2.1 在授权 FNOS 采集脱敏结构差异清单

由具有 FNOS 授权只读权限的 Codex 运行（输出仅含相对路径、SHA-256、行数、导入模块名、符号级 AST 哈希与 `<module>` 顶层语句 AST 哈希；**扫描前校验根目录及其解析目标、自动剪枝敏感目录、拦截指向敏感目标或非 `.py` 目标的软链，不输出源码正文、字符串字面量与绝对路径**）：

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

## 3. Track 1A 交付物登记入口：现场关键安全阻塞与离线候选实现

### 3.1 现场确认的 Workflow MCP 接口与上线阻塞（`wf_deliverable_add` 严禁直接放行）

PR #19 现场复核与 [Workflow MCP 现场接口摘录](WORKFLOW_MCP_INTERFACE.md)（PR #20 `0bdb4f8`）证实：
1. **已核实既有工具签名**：
   - **`wf_deliverable_add`（继续排除在白名单外）**：全部入参为 `string`，必填 `project_id`、`name`、`role`，可选 `path`、`note`、`status`（`ready`/`waived`）、`stage`、`actor`；
   - **`wf_deliverables`（只读）**：必填 `project_id`，可选 `stage`；
   - **`wf_project_get`（只读）**：必填 `project_id`；
   - **`wf_capabilities`（只读）**：无参数。
2. **已核实真实词表**：
   - **10 阶段顺序**：`signed` → `contract_check` → `project_created` → `handoff` → `planning` → `dispatched` → `executing` → `writeback` → `acceptance` → `closed`；
   - **4 角色词表**：`sales`、`project`、`technical`、`boss`。
3. **两项高危阻塞**：
   - `wf_deliverable_add` 同时接受 `status=ready` 与 `status=waived`，直接加入白名单会在 `DEC-03` 前开放无审批豁免；
   - 当前仅确认**服务级 Bearer**，后端如何绑定实际用户/角色尚未核实，旧工具的 `role` 与 `actor` 均为客户端输入。
4. **Track 1A 必要架构前置**：须提供独立 ready-only 登记入口（候选名 `wf_deliverable_register_ready`），**服务端硬编码固定 `status="ready"`**，**客户端禁止传入 `status`/`role`/`actor`/`waiver*`**，且由服务端鉴权层注入已验证调用者上下文（缺失或仅服务级 Bearer 时拒收）。
5. **当前现场状态**：默认档案与技术档案的白名单**均维持现状未改动**；各阶段必交物目录、`DEC-06` 角色矩阵与真实服务挂接仍待验证。

### 3.2 已落地的受控离线资产

- **候选契约与接口摘录**：[`contracts/C-DELIVERABLE-001.md`](../contracts/C-DELIVERABLE-001.md)（[`CONTRACT_REFERENCES.yaml`](../CONTRACT_REFERENCES.yaml) 中 `enabled: false`、`evidence_status: PENDING`）· [`WORKFLOW_MCP_INTERFACE.md`](WORKFLOW_MCP_INTERFACE.md)。
- **领域层离线实现**：[`deliverable_registry.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/deliverable_registry.py) + [`deliverable_catalog.json`](../tests/fixtures/maintenance/deliverable_catalog.json) + [`test_deliverable_registry.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/tests/test_deliverable_registry.py)（`DR#01–25`）。
- **Workflow MCP 候选 ready-only 入口**：[`workflow_ready_entry.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/workflow_ready_entry.py) + [`workflow_ready_catalog.json`](../tests/fixtures/maintenance/workflow_ready_catalog.json) + [`test_workflow_ready_entry.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/tests/test_workflow_ready_entry.py)（`WRE#01–27`）：
  - 直接对齐已核实的 4 个 Workflow MCP 工具原语、10 阶段顺序与 4 角色词表；
  - 锁定 `ExecutionMode.SYNTHETIC_OFFLINE`，拒绝 `WorkflowRolePolicy(confirmed=True)`（待 `DEC-06`）、非合成目录/后端与仅 `service_bearer_only` 的调用者上下文；
  - 客户端仅允许 `string` 入参 `project_id`、`name` 及可选 `stage`/`path`/`note`（显式 `null` 与尾部换行均拒收），显式拒收 `status`、`role`、`actor`、`waiver*`；
  - 只读核验 `wf_project_get` 与 `wf_deliverables`（遇任意失败信封、截断标记、条目错误或读异常立即返回 `REJECTED` + `BACKEND_READ_ERROR` 并记审计、阻断写入）；下游 `WorkflowBackend.wf_deliverable_add` 契约及 `SyntheticWorkflowBackend` 在互斥锁内原子复核项目当前阶段与 `(project_id, stage, name)` 唯一性（并发同键严格只写一次，其余返回 `DUPLICATE`）；写结果不确定（异常、歧义或缺少 `committed=False` 证明）返回 `MANUAL_REVIEW`（`BACKEND_WRITE_UNCERTAIN`）并记审计、禁止盲重试；
  - `validate_allowlist_safety()` 白名单守卫**永久排除混合写工具 `wf_deliverable_add`**（`DEC-03` 仅针对未来独立豁免工具）；SHA-256 防篡改审计链 `verify_workflow_audit_chain()` 支持独立可信末端锚点 `WorkflowAuditAnchor(count, head_hash)` 检测尾部截断、全量清空与尾部伪造分叉。

### 3.3 建议的 Hermes 工作流 MCP 白名单变更草案（未部署，严禁直放 `wf_deliverable_add`）

```diff
 workflow_mcp_allowlist:
   # 既有已放行工具（默认与技术档案当前均维持现状）
   - wf_project_get
   - wf_deliverables
   - wf_capabilities
+  # Track 1A-1 候选新增（须完成后端用户/角色绑定、真实服务挂接、必交物目录与 DEC-06 后启用）
+  # 严禁直接放行既有工具 wf_deliverable_add（因其同时接受 status=waived 且信任客户端 role/actor）
+  - wf_deliverable_register_ready
   # 明确排除（待 DEC-03 确认角色与审批条件后再单独评审）
   # - wf_deliverable_add          # DO NOT ALLOWLIST DIRECTLY (exposes status=waived)
   # - PENDING_WAIVER_TOOL_EXCLUDED_UNTIL_DEC_03
```

---

## 4. 具体阻塞项与剩余待决事项

### 4.1 实施阻塞项（Blockers）

| 阻塞编号 | 类别 | 具体阻塞说明 | 解阻塞所需输入（脱敏） |
|---|---|---|---|
| **B1** | Phase 2B 硬化与受控发布 | 现网加载 v0.1.0 全部 17 文件已归档至 [源码与来源清单](../ops/fnos/companyos-integration/README.md)（PR #20 `0bdb4f8`，保留原始字节）；独立复核复现 9 项旧插件边界问题，且受控发布与加载校验链尚未切通。 | 单开 Phase 2B 硬化 PR 修复 9 项边界并完成隔离回归，再确定受控发布与加载校验流程。 |
| **B2** | **服务端身份绑定与真实服务挂接** | 现网仅确认服务级 Bearer，后端如何绑定实际用户/角色尚未核实；`wf_deliverable_add` 混用 `status=waived` 且 `role`/`actor` 为客户端输入，不能直接放行。 | 核实并落实服务端用户/角色身份绑定机制，将候选 `wf_deliverable_register_ready` 挂接至真实 Workflow MCP 服务端并通过沙箱回归。 |
| **B3** | 各阶段必交物目录待确认 | [现场接口摘录](WORKFLOW_MCP_INTERFACE.md) 已核实 10 阶段顺序与 4 角色词表，但各阶段真实必交物目录（`stage -> required names`）仍待确认（当前使用合成占位夹具 `workflow_ready_catalog.json`）。 | 确认脱敏后的各阶段必交物名称枚举清单。 |
| **B4** | 权限决策缺失（`DEC-06`） | 4 个角色（`sales`、`project`、`technical`、`boss`）在各阶段可登记哪类交付物尚未获业务方确认（默认全拒绝）。 | 业务方签字确认 `DEC-06` 角色授权矩阵。 |

### 4.2 冻结边界与剩余业务决策（`DEC-01` – `DEC-06`）

- **`DEC-01` / `DEC-02`**（Phase 0A，保持冻结）：技术通知消费归属、目标技术群/通道，以及 33 条存量积压的摘要/补发处置策略。未落定前不部署、不外发、不清理队列。
- **`DEC-03`**（Phase 1A 豁免，仅方案）：受控豁免工具的允许操作角色、审批链与强制 `waiver_reason` 规则。
- **`DEC-04`**（Phase 1B）：历史无合同在途项目的切分日 `legacy_cutover_date` 与补录截止要求。
- **`DEC-05`**（Phase 3）：正式售后 SLA 口径与 P08 权利负责人。
- **`DEC-06`**（Phase 1A 交付物登记）：交付物登记入口的角色授权矩阵（`sales`/`project`/`technical`/`boss` × 10 阶段 × 交付物）及受控引用命名空间约定。
