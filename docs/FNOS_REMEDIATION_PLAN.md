# FNOS 现场问题分阶段整改与演进规划（Antigravity → Codex 交接）

- **规划角色**：Antigravity（基于现场只读复测事实提出分阶段方案、验收证据与回滚方法）
- **输入现场基线**：`ops/fnos-field-feedback` @ [`ed3fb2a`](https://github.com/Xoone0/company-os/commit/ed3fb2a67fd7a651c978f265efc055b005d9b8fd)（已合入 `main` @ `b110f49` / PR #16）
- **域边界**：严格仅限 `COMPANY` 公司业务单线；本规划不引入任何非公司业务线路、真实客户 PII、生产凭据或内网主机地址
- **核心原则**：**先止血现场真实卡点、先旁路只读验证再切强门禁、先收敛来源链再统一发布、每一步均具备可验证证据与分钟级回滚预案**

---

## 1. 现场实况复测关键结论（对齐 `ed3fb2a`）

本规划直接采信 2026-11-28 FNOS 只读复测纠偏结论，确保不改错方向：

| 复测项 | FNOS 现场实测事实 | 与本仓实现的对齐结论 | 整改归属 |
|---|---|---|---|
| **CordysCRM 客户详情** | 原生后端 `GET /account/get/{id}` 返回 HTTP 200 + 业务码 `100200`（ID 一致）；`companyos-integration` 已覆盖使用路径参数；仅**现场只读 MCP 的 `cordys_get(kind=customer)`** 误用 `GET /account/get?id=…` 返回 `text/plain` 致 `JSONDecodeError` | 仓库 [`crm_adapter.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/adapters/crm_adapter.py) 的 `GET /account/get/{id}` **完全正确，保持不变** | 修复 **FNOS 现场只读 MCP 的 `cordys_get(kind=customer)` 路由**（Phase 0B，可先行推进；线索/商机/联系人另行核验） |
| **CordysCRM 分页边界** | 原生 `POST /account/page` 接受 `pageSize <= 500`（`501` 返回 HTTP 400 + 业务码 `100400`）；单轮 `100 + 80 = 180` 无重复；现场 MCP 硬限制为 `100` | 规划中区分**原生后端上限（`500`）**与**当前 MCP 暴露上限（`100`）**；另注意原生响应带业务码 `100200`/`100400` 外层信封，接入只读适配前须核验外层 JSON 键名 | 清单 A1/A4 补取跨时间一致性与外层信封结构（Phase 3） |
| **OTOBO 技术通知队列** | OTOBO v11.0.18 运行中，事件桥已入队 `33` 条技术通知，均无投递确认；默认档案定时任务仅消费项目经理队列，技术网关档案处于停用状态 | 正在影响现场技术侧正常接收工单，列为**最高优先级止血项**（等待 `DEC-01`/`DEC-02` 落定后实施） | 打通技术通知消费、外发前落盘、回执写入前中断保护与 ACK 闭环（Phase 0A） |
| **签约/交付在途兼容** | 商机桥按阶段自动立项；库中已有 `1` 个技术执行阶段在途项目且**合同编号为空**；Hermes 工作流 MCP 白名单缺少「交付物登记」与「豁免」工具 | 若直接将仓内强校验写入线上会阻断在途项目；本轮已在 [`handover_delivery_service.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/handover_delivery_service.py) 补齐 `legacy_grandfathered` 历史豁免（含立项日期与切分日核验、转正式维保前 `signed` 强制门禁）与严格规则旁路审计 `run_shadow_compliance_audit` | 先补白名单工具 + 旁路只读审计 + 历史项目豁免（Phase 1） |
| **CRM 审批一致性** | 2 笔审批拒绝源自「提交数据 ≠ 获批数据」；1 笔更新重批成功；1 笔新建复核发现唯一同名客户并沿用 | 已在仓内沉淀 [`approval_guard.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/approval_guard.py) 与合成回归测试 [`test_approval_guard.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/tests/test_approval_guard.py)（`AG#01–07`） | 收敛插件 3 个漂移文件时对齐审批一致性校验（Phase 1C / 2） |
| **运行插件与来源链** | `companyos-integration` v0.1.0 无 Git 工作树，16 个 `.py` 文件中有 3 个（工具注册、审批 API、Cordys 适配器）在工作区与加载插件间漂移；OTOBO MCP 构建输入与运行镜像 SHA-256 一致但缺 Git 提交锚点 | 仓内新版模块尚未接入 FNOS 运行路径，可安全分阶段收敛 | 先比对 3 个漂移文件、冻结手改挂载，再建 `SOURCE→BUILD→IMAGE→CONTAINER` 账本（Phase 2） |

---

## 2. 分阶段整改路线（按业务阻塞与兼容风险排序）

### Phase 0（P0｜立即止血：按依赖拆分推进 2 项故障）

> **FNOS 上线顺序说明**：
> - **Track 0B（`cordys_get(kind=customer)`）可先行独立推进**：原生客户详情路由已有现场实测证据，不依赖业务决策，可先准备只读 MCP 的 `kind=customer` 路由修复与现场验收；**线索、商机、联系人详情须分别只读核验原生后端后再改，严禁一并套用**。
> - **Track 0A（OTOBO 技术通知闭环）等待 2 项业务决定落定后实施**：须先确认 `DEC-01`（由哪个 Hermes 任务消费 + 发往哪个技术群/通道）与 `DEC-02`（33 条存量积压处置方式；双方均倾向**合并为 1 条脱敏摘要**以方便一次核对并控制通知量）。未确认前保持不部署、不外发、不处理积压。

#### Track 0B（可先行独立推进）：修复 FNOS 现场只读 MCP `cordys_get(kind=customer)` 详情路由

- **受影响组件**：FNOS 现场只读 Cordys MCP 服务中 **`cordys_get(kind=customer)`** 工具分支（**不改动**本仓已与原生一致的 `CordysCRMAdapter.detail_request`，亦**不提前修改**未经单独实测的线索/商机/联系人详情路由）。
- **变更要点**：
  1. 仅针对 `kind=customer`，将请求路由由 `GET /account/get?id=...` 改为路径参数 `GET /account/get/{urllib.parse.quote(cid.strip(), safe="")}`，与原生后端及 `companyos-integration` 保持一致；线索、商机、联系人保持现状并列入后续单独只读核验项。
  2. 补齐空白 ID 与路径点段（`"."` / `".."`）前置拦截（与本仓 `CRM#47` 保持同一边界）。
  3. 校验 `Content-Type` / JSON 解析及业务码 `100200`；若上游返回非 JSON（如 `text/plain`）或非 `100200`，返回结构化错误信封，不再抛出裸 `JSONDecodeError`。
- **验收证据**：
  1. 通过修复后的只读 MCP `cordys_get(kind=customer)` 查询同一可见客户，返回有效 JSON 且 `id` 与列表结果一致；
  2. 传入空白、`".."` 或不存在的 ID 时返回可解释的结构化错误，无未捕获 `JSONDecodeError`；
  3. 原有 `list` / 写入 / 审批路径及未修改的其他实体类型只读复检正常。
- **回滚方法**：
  - 上线前保存旧版 MCP 服务文件副本并记录 SHA-256；若异常直接还原旧文件并重启只读 MCP 容器（耗时 < 1 分钟）。

- **2026-11-28 现场验收**：对既有 `cordys-mcp` 挂载源码实施 [客户详情修复](../ops/fnos/cordys-mcp/server_cordys.py)，并重启该服务。实际 MCP 接口核对通过：未鉴权请求为 HTTP 401，工具清单 9 项，客户列表可读，同一个客户的详情 ID 与列表一致；空白、点段及不存在的 ID 返回结构化错误。线索、商机和联系人的路由维持原有行为，线索详情及客户列表也通过合成回归。
- **复现和回滚**：在 [Cordys MCP 源码目录](../ops/fnos/cordys-mcp) 运行 `python -B -m unittest -v test_track0b`。旧版挂载文件的 SHA-256 为 `d652167d751a3c8ca1e2830835530065f344ea6cc7abe6dafcc0851dcb46f70c`。仓库源码及 FNOS 挂载文件的 SHA-256 均为 `84a0c677eadd03397870e0a36ee89fa299af00cc15a16fd177a60e3055d31689`。容器复用原镜像 `sha256:ae4e8b7c575fabea88a029b6cae757f342ca2525e07f7c22272d5105c346b35e`。回滚快照标识为 `track0b-84a0c677`。

#### Track 0A（等待 `DEC-01` / `DEC-02` 后推进）：打通 33 条 OTOBO 技术侧通知投递闭环

- **受影响组件**：工作流待发通知队列数据库、OTOBO 事件桥（保持只写队列不动）、`Company Hermes` 默认档案定时任务 / 技术网关档案。
- **实施前需业务方确认（2 项）**：
  1. **`DEC-01` 消费归属与目标接收端**：选择 **(A)** 重新启用独立「技术网关档案」消费技术队列，还是 **(B)** 在当前稳定运行的默认 Hermes 档案下新增独立定时消费任务，并明确目标技术群或通道。
  2. **`DEC-02` 既有 33 条存量积压策略**：选择 **(A) 推荐（倾向方案）** — 对切分时间点（`cutoff_ts`）前的 `33` 条积压汇总生成 **1 条脱敏补发摘要** 便于接收人一次核对并控制通知量，随后原子置为 `suppressed_with_digest`，新入队事件按单条正常投递；或 **(B)** 逐条限流补发（每批 ≤ 5 条、间隔退避）。
- **设计要求（幂等 + 外发前落盘 + 回执写入前中断保护）**：
  - **两阶段外发状态机**（严格区分「未发送」与「已外发但本地回执写入前中断」）：
    - `queued` → `claimed`（带 `worker_id`、`attempt_id` 与租约 `lease_expires_at`；仅限**外发前**失败时可安全退回 `queued`）
    - `claimed` → `sending`（**发起外部通道请求前必须先落盘** `sending`、`dispatch_started_at` 与派生自 `dedupe_key` 的 `idempotency_token`）
    - `sending` → `delivered`（收到目标端成功回执后写入 `delivered_at` 与脱敏 `receipt_id`）
    - 确认未被通道受理的暂态失败（如连接前拒绝、通道明确返回 HTTP 429/502/503 未受理）→ `retry_wait`（退避重试，上限 N 次后进 `dead_letter` 人工告警）
    - **回执写入前中断 / `sending` 租约超时（结果未明）**：
      - 若目标通道支持原生 `idempotency_token` 或回执查询 API：先按 `idempotency_token` 对账，已送达则补写 `delivered` + `receipt_id`（不重发），确认未送达才转 `retry_wait`；
      - 若目标通道不支持原生幂等/回执查询（如常见群机器人 Webhook）：**严禁自动盲目重发**，转入 `ack_uncertain`（人工待对账）并输出单条低噪声告警，标注「可能已送达但回执写入前中断」，待值守核对后执行显式确认（`mark_delivered`）或显式人工重发（`requeue_once`），**且不得阻塞队列内其余正常记录的消费**。
  - **幂等去重键与摘要批次保护**：
    - 单条去重键：`dedupe_key = (source="otobo", ticket_id, event_type, event_fingerprint)`。
    - 存量 `33` 条摘要（方案 A）同样先落盘 `digest_batch`（绑定 `cutoff_ts`、33 条记录 ID 清单与确定性 `digest_dedupe_key`，置 `sending`）再外发；收到回执后在同一事务内更新 `digest_batch=delivered` 与 33 条记录 `suppressed_with_digest`；若回执写入前中断则批次进入 `ack_uncertain`，严禁重复触发摘要群发。
- **验收证据**：
  1. **正常单条投递闭环**：选定接收端收到 1 条受控测试技术通知，留存脱敏回执标识；队列记录状态变为 `delivered` 且 `delivered_at`、`receipt_id` 非空；
  2. **已确认幂等复跑**：立即重复触发消费脚本 1 次，新增投递数严格等于 `0`；
  3. **故障注入补测（回执写入前中断，P1 必测）**：使用受控测试记录触发消费，在目标端返回成功回执之后、本地数据库写入 `delivered`/`receipt_id` 之前人为中断（测试钩子模拟落盘异常），验证：
     - 该记录停留在 `sending` 并在租约到期后转入 `ack_uncertain`（或通过通道原生对账 API 补齐 `delivered`），绝不退回 `queued` 造成重复轰炸，也不静默丢弃；
     - 租约到期后再次运行消费脚本，**新增外发数严格等于 `0`**，且同一批次后续新增的受控测试记录仍可正常投递并完成 ACK；
     - 人工核对后通过显式确认命令补录回执并闭环；
  4. **存量与既有回归**：原 `33` 条存量记录按 `DEC-02` 确认方案完成处置（无遗留未确认死记录），且既有项目经理队列消费不受影响。
- **回滚方法**：
  - 停用新增技术通知消费任务（或将环境变量置为 `DRY_RUN=true`），不删除队列原始记录与 `ack_uncertain` 审计记录，OTOBO 事件桥继续正常入队，零数据丢失。

---

### Phase 1（P1｜解除工作流操作卡点 + 旁路只读守卫与历史在途项目兼容）

#### Track 1A：补齐 Hermes 工作流 MCP 工具白名单（第一批先收敛交付物登记；豁免待 `DEC-03`）

- **受影响组件**：`Company Hermes` 工作流 MCP 白名单配置、工作流服务交付物登记与豁免 API。
- **仓内已落地（纯离线候选，未部署 FNOS）**：
  - 候选契约 [`C-DELIVERABLE-001.md`](../contracts/C-DELIVERABLE-001.md) 与领域层实现 [`deliverable_registry.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/deliverable_registry.py)（`DR#01–25`）；
  - 基于 [Workflow MCP 现场接口摘录](WORKFLOW_MCP_INTERFACE.md) 已核实工具签名（`wf_deliverable_add`、`wf_deliverables`、`wf_project_get`、`wf_capabilities`）、10 阶段顺序与 4 角色词表（`sales`/`project`/`technical`/`boss`）的候选 ready-only 入口 [`workflow_ready_entry.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/workflow_ready_entry.py)（`wf_deliverable_register_ready`，合成回归 [`test_workflow_ready_entry.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/tests/test_workflow_ready_entry.py)，`WRE#01–27`）：服务端注入 `VerifiedCallerContext`（缺失或仅 `service_bearer_only` 时拒收）、客户端禁用 `status`/`role`/`actor`/`waiver*`、固定 `status="ready"`、白名单永久排除混合的 `wf_deliverable_add`、离线后端原子校验阶段与并发同键唯一写入、读失败信封/异常阻断写入并审计、写结果不确定转 `MANUAL_REVIEW` 并审计且不盲重试，以及带独立可信末端锚点 `WorkflowAuditAnchor` 的防篡改审计链。
  - **2026-11-28 现场确认上线阻塞**：现网既有工具 `wf_deliverable_add` **同时接受 `status=ready` 与 `status=waived`**，且仅确认服务级 Bearer（`role`/`actor` 为旧工具客户端输入）；因此**严禁直接放行 `wf_deliverable_add`**，默认与技术档案白名单均维持现状。详情见 [Hermes 插件来源收敛与 Track 1A 阻塞报告](HERMES_PLUGIN_SOURCE_CONVERGENCE.md)。
- **分批变更要点**：
  - **Track 1A-1（独立 `ready` 登记入口，当前仍待验证挂接与解阻塞 B2–B4）**：核实后端用户/角色绑定机制并将候选 `wf_deliverable_register_ready` 挂接至真实 Workflow MCP 服务，确认各阶段必交物目录与 `DEC-06` 角色授权矩阵后，再将该独立工具加入白名单；
  - **Track 1A-2（受控豁免，仅方案，待 `DEC-03`）**：白名单当前**排除 `wf_deliverable_add` 与任何豁免工具**；待 `DEC-03` 确认允许角色与审批链后，再独立实现强制非空 `waiver_reason`、审批角色标识与防篡改审计记录的豁免工具，严禁无理由静默跳过交付物。
- **验收证据**：解阻塞后使用测试/沙箱流程完成 1 次授权角色交付物登记（含服务端固定 `ready`、未验证/仅服务级 Bearer 调用者拒收、幂等重放、未授权角色拒收与审计链核验）；豁免操作待 `DEC-03` 后单独验收。
- **回滚方法**：从白名单配置移除新增独立工具名并重载 Hermes 配置，不影响工作流数据库结构。

#### Track 1B：D2/D3 业务守卫采用「先旁路只读审计 + 历史项目豁免」平滑接入

- **受影响组件**：FNOS 只读巡检脚本（调用本仓 [`handover_delivery_service.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/handover_delivery_service.py) 与 [`maintenance_service.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/maintenance_service.py)），**暂不介入现有商机桥与工作流写路径**。
- **历史数据缺字段兼容策略（已在仓内代码落地，`HD#08–11`）**：
  1. **切分日（`legacy_cutover_date`）与立项日期（`created_on`）双核验机制**：由业务方指定正式切分日；任何标为 `legacy_grandfathered=True` 的交接单（`C-HANDOVER-001`）或交付项目（`C-DELIVERY-001`）**必须同时提供**非空 `legacy_waiver_reason`、显式 `legacy_cutover_date` 与有效立项日期 `created_on`（且 `created_on <= legacy_cutover_date`、`created_on <= as_of`），方可兼容当前技术执行阶段、合同编号为空的 `1` 个历史在途项目继续推进。
  2. **切分日后新建项目或缺少切分日/立项日期**：一律拒收（`assess_handover_for_delivery` 置 `MANUAL_REVIEW`、`DeliveryLedger.build` 抛出 `DeliveryContractError`），确保历史豁免不会演变为永久后门。
  3. **转正式维保前严格 Fail-Closed**：即便在途施工项目获豁免运行，其施工工单仍被自动隔离不计入售后逾期；**进入正式 `ACTIVE` 维保前，无论是否曾获历史豁免，均强制独立核验合同编号非空且 `contract_status == "signed"`**（`void` / `pending_approval` / `unknown` 一律阻断并保持 `待人工核实`）。
  4. **严格规则旁路只读巡检**：`run_shadow_compliance_audit` 始终按**严格** `C-HANDOVER-001`/`C-DELIVERY-001` 规则全量审计（不因 `legacy_grandfathered` 跳过严格违规，并覆盖未知客户、未签署合同、未知交付阶段、缺失验收单号、无效/未来日期与残缺维保有效期），每日输出脱敏巡检摘要（`strict_violations`、`legacy_grandfathered_projects`、`missing_contract_refs`）；仅当 `strict_violations`、`missing_contract_refs` 与 `legacy_grandfathered_projects` 全部清零时 `ready_for_strict_enforcement` 才为 `True`。
- **验收证据**：旁路巡检脚本对脱敏导出快照运行成功，正确将 `1` 个无合同历史在途项目同时归入 `legacy_grandfathered_projects`、`missing_contract_refs` 与严格校验待整改项 `strict_violations`（`ready_for_strict_enforcement=False`），其余合规项目无严格违规，且不对线上数据库产生任何写操作。
- **回滚方法**：停用只读旁路巡检定时任务即可，零线上副作用。

#### Track 1C：批量 CRM 审批防篡改与唯一同名客户复用回归（仓内已落地）

- 已将现场 2 笔审批拒单（提交 ≠ 获批）与 1 笔新建唯一同名复用案例抽象为 [`approval_guard.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/approval_guard.py) 与 [`test_approval_guard.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/tests/test_approval_guard.py)（`AG#01–07`）。
- 后续收敛 `companyos-integration` 审批 API 漂移文件时，直接对照该契约验证：
  - 提交与获批载荷逐字段比对（严格区分「字段缺省」与「显式提交 `null` 清空」及 `bool`/`int` 类型）不一致 → `REJECT_MISMATCH`；
  - `update` 更新审批**必须**在获批载荷内显式绑定目标客户 `id == target_customer_id`（缺失/空值/不一致均 → `REJECT_MISMATCH`；若传入完整存量客户清单且目标 ID 不在其中 → `MANUAL_REVIEW_AMBIGUOUS`）；
  - `create` 新建审批**必须**基于完整 `CustomerPage`（来自 `list_all_customers()`，且 `len(items) == total`、无重复 ID；拒绝 `None`、未带 `total` 的裸列表或残缺分页）：命中 **1** 条精确同名存量客户 → `REUSE_EXISTING`；命中 **≥ 2** 条 → `MANUAL_REVIEW_AMBIGUOUS`（严禁猜测）。

---

### Phase 2（P1–P2｜供应链与 `SOURCE → BUILD → IMAGE → CONTAINER` 来源链收敛）

- **受影响组件**：`companyos-integration` v0.1.0（工作区副本 vs. 已加载插件 3 个差异文件）、`OTOBO MCP` + 事件桥、`Workflow MCP`、`CordysCRM MCP`。
- **2026-11-29 核查与归档进展（见 [Hermes 插件来源收敛报告](HERMES_PLUGIN_SOURCE_CONVERGENCE.md)）**：
  - Phase 2A 基线已合入 `ops/fnos-field-feedback`（PR #20，`0bdb4f8`）：现网加载 v0.1.0 全部 17 个文件与逐文件 SHA-256 归档于 [Hermes 加载源码与来源清单](../ops/fnos/companyos-integration/README.md)（镜像隔离 68 项集成 + 4 项专项回归通过，原始字节冻结保留）。
  - 独立复核对照 `CordysCRMAdapter`、`AG#01–07` 与审计链规则复现的 9 项旧插件边界问题（含 `customer.get`/分页/错误码、`customer.update` 绑定与读合并、`policy` 空列表 Fail-Open、`api._params` 异常、`.head` 损坏重置与明文名称入审计、OTOBO 错误信封）单列为 **Phase 2B 独立硬化 PR**，与基线归档严格解耦。
- **实施顺序**：
  1. **Phase 2A 基线归档（已合入）→ Phase 2B 独立硬化与受控发布**：在不破坏历史基线追溯的前提下，针对已归档 `ops/fnos/companyos-integration/` 逐项修复 9 项硬化发现并完成镜像隔离验证，冻结直接手改绑定挂载目录。
  2. **登记首批来源链账本（回填 [`PRODUCTION_READINESS.md`](PRODUCTION_READINESS.md) 清单 D1）**：
     - 第 1 批：`companyos-integration` 插件（风险最高，直接参与 CRM 审批与工具注册）；
     - 第 2 批：`OTOBO MCP`（已有构建输入与运行镜像 SHA-256 一致基础，补齐权威 Git Commit 即可闭环）及 OTOBO 事件桥；
     - 第 3 批：`CordysCRM MCP`（Track 0B 客户详情已入 `ops/fnos/cordys-mcp/`，后续核验其他实体后固化版本）与 `Workflow MCP`。
- **验收证据**：每个组件具备完整的非秘密 `Git Commit → 文件/构建产物 SHA-256 → 镜像 Digest → 运行容器名` 四元组，重启容器后运行版本与登记一致。
- **回滚方法**：保留变更前容器镜像 Digest 与旧挂载目录只读快照，按 Digest 回滚重启。

---

### Phase 3（P2｜解锁 `C-TICKET-001` 与受控只读验收）

- **受影响组件**：P07 `C-TICKET-001` 契约、P05 `CordysCRMAdapter` 外层业务码适配与 `ExecutionMode.READONLY_VERIFIED` 沙箱。
- **关键取证项（需现场 Codex / 业务方配合）**：
  1. **OTOBO `GenericInterface` 脱敏字段导出（清单 B1）**：从运行中的 OTOBO v11.0.18 两个 `GenericInterface` 服务中导出脱敏操作路径、请求/响应键名、状态/优先级枚举与时间戳时区格式，用于将 [`C-TICKET-001.md`](../contracts/C-TICKET-001.md) 升级为 `VERIFIED_SCHEMA`。
  2. **CordysCRM 外层业务码与跨时间分页复测（清单 A1/A4）**：确认 `100200`/`100400` 外层 JSON 结构与 `list`/`total` 嵌套路径，以及并发新增/删除时翻页 `total` 行为；并对线索、商机、联系人详情路由分别完成原生只读核验。
  3. **业务规则签字（清单 B2 / C）**：由售后负责人确认正式 SLA 口径（当前现场 SLA 配置数为 `0`），由内容权利人确认 P08 存量索引与发布角色。

---

## 3. 业务方待确认决策汇总（实施门禁）

| 编号 | 关联阶段 | 待业务方确认事项 | 默认保守策略（未确认前） |
|---|---|---|---|
| **DEC-01** | Phase 0A | 技术通知消费方式（重启技术网关档案 vs. 默认档案独立任务）及目标技术群/通道 | 保持现状不自动外发（不阻断 Track 0B 先行） |
| **DEC-02** | Phase 0A | 存量 `33` 条待发技术通知处置方式（双方均倾向：合并为 1 条脱敏摘要便于一次核对并控量） | 冻结存量队列不批量倾泻 |
| **DEC-03** | Phase 1A | 工作流 MCP「豁免」工具的允许操作角色与强制审批条件 | 严禁直放 `wf_deliverable_add`，登记入口固定 `ready` 并拒收 `waiver*` / `status=waived` |
| **DEC-04** | Phase 1B | 历史无合同在途项目的切分日（`legacy_cutover_date`）与补录截止要求 | 仅运行只读旁路巡检，不阻断现网写入 |
| **DEC-05** | Phase 3 | 正式售后 SLA 口径（响应/解决时限、暂停与升级）及 P08 权利负责人 | 保持 `UNVERIFIED` / `HOLD_FOR_REVIEW` |
| **DEC-06** | Phase 1A | 工作流 MCP「交付物登记」工具的角色授权矩阵（`sales`/`project`/`technical`/`boss` × 10 阶段 × 交付物）及受控引用命名空间 | `deny_all()` 默认全拒绝，默认与技术档案白名单保持不变 |

---

## 4. 后续实施回写记录表（供 Codex 上线后回填至 `ops/fnos-field-feedback`）

| 阶段 / Track | 候选 Git Commit | FNOS 实际部署版本 / 文件 SHA-256 | 现场只读/功能验收证据（脱敏） | 既有业务回归结论 | 回滚快照标识 | 状态 |
|---|---|---|---|---|---|---|
| Phase 0B（`cordys_get(kind=customer)` 路由修复） | [源码和合成回归](../ops/fnos/cordys-mcp) | `cordys-mcp` 源码 `84a0c677…` | 客户详情 ID 与列表一致，空白、点段和不存在 ID 返回结构化错误 | 既有鉴权和客户列表通过，工具清单仍为 9 项 | `track0b-84a0c677`，旧源码 `d652167d…` | `VERIFIED`（FNOS 实测） |
| Phase 0A（技术通知闭环，待 `DEC-01`/`DEC-02`） | `PENDING` | `PENDING` | `PENDING` | `PENDING` | `PENDING` | `OPEN` |
| Phase 1A（独立 `ready` 登记入口；豁免待 `DEC-03`） | [契约、接口摘录与候选 ready-only 入口](../contracts/C-DELIVERABLE-001.md)（`DR#01–25` + `WRE#01–27`） | `PENDING`（`wf_deliverable_add` 永久排除） | 离线 `DR#01–25` + `WRE#01–27` 通过；[现场接口](WORKFLOW_MCP_INTERFACE.md) 已核实 4 工具/10 阶段/4 角色，待后端身份绑定、必交物目录、`DEC-06` 与真实服务挂接 | 默认与技术档案白名单均维持现状 | `N/A`（未部署） | `BLOCKED`（待身份绑定/目录/`DEC-06`/挂接） |
| Phase 1B（旁路只读审计 + 历史豁免） | `PENDING` | `PENDING` | `PENDING` | `PENDING` | `PENDING` | `OPEN` |
| Phase 2（基线归档 + Phase 2B 硬化 + 清单 D1） | [Hermes 加载源码与来源清单](../ops/fnos/companyos-integration/README.md)（PR #20 `0bdb4f8`） | 现网加载 v0.1.0 17 文件 SHA-256 已归档 | 镜像隔离核验 68 项集成 + 4 项专项回归通过；独立复核 9 项硬化清单转入 Phase 2B | 未改动 FNOS 加载插件，待 Phase 2B 硬化与受控发布核验 | `N/A`（未部署） | `ARCHIVED`（Phase 2B 硬化待开展） |
| Phase 3（`C-TICKET-001` 脱敏取证） | `PENDING` | `PENDING` | `PENDING` | `PENDING` | `PENDING` | `OPEN` |
