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
| **CordysCRM 客户详情** | 原生后端 `GET /account/get/{id}` 返回 HTTP 200 + 业务码 `100200`（ID 一致）；`companyos-integration` 已覆盖使用路径参数；仅**现场只读 MCP 的 `cordys_get`** 误用 `GET /account/get?id=…` 返回 `text/plain` 致 `JSONDecodeError` | 仓库 [`crm_adapter.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/adapters/crm_adapter.py) 的 `GET /account/get/{id}` **完全正确，保持不变** | 修复 **FNOS 现场只读 MCP 的 `cordys_get` 路由**（Phase 0B） |
| **CordysCRM 分页边界** | 原生 `POST /account/page` 接受 `pageSize <= 500`（`501` 返回 HTTP 400 + 业务码 `100400`）；单轮 `100 + 80 = 180` 无重复；现场 MCP 硬限制为 `100` | 规划中区分**原生后端上限（`500`）**与**当前 MCP 暴露上限（`100`）**；另注意原生响应带业务码 `100200`/`100400` 外层信封，接入只读适配前须核验外层 JSON 键名 | 清单 A1/A4 补取跨时间一致性与外层信封结构（Phase 3） |
| **OTOBO 技术通知队列** | OTOBO v11.0.18 运行中，事件桥已入队 `33` 条技术通知，均无投递确认；默认档案定时任务仅消费项目经理队列，技术网关档案处于停用状态 | 正在影响现场技术侧正常接收工单，列为**最高优先级止血项** | 打通技术通知消费、幂等去重与 ACK 闭环（Phase 0A） |
| **签约/交付在途兼容** | 商机桥按阶段自动立项；库中已有 `1` 个技术执行阶段在途项目且**合同编号为空**；Hermes 工作流 MCP 白名单缺少「交付物登记」与「豁免」工具 | 若直接将仓内强校验写入线上会阻断在途项目；本轮已在 [`handover_delivery_service.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/handover_delivery_service.py) 补齐 `legacy_grandfathered` 历史豁免与只读旁路审计 `run_shadow_compliance_audit` | 先补白名单工具 + 旁路只读审计 + 历史项目豁免（Phase 1） |
| **CRM 审批一致性** | 2 笔审批拒绝源自「提交数据 ≠ 获批数据」；1 笔更新重批成功；1 笔新建复核发现唯一同名客户并沿用 | 已在仓内沉淀 [`approval_guard.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/approval_guard.py) 与合成回归测试 [`test_approval_guard.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/tests/test_approval_guard.py)（`AG#01–05`） | 收敛插件 3 个漂移文件时对齐审批一致性校验（Phase 1C / 2） |
| **运行插件与来源链** | `companyos-integration` v0.1.0 无 Git 工作树，16 个 `.py` 文件中有 3 个（工具注册、审批 API、Cordys 适配器）在工作区与加载插件间漂移；OTOBO MCP 构建输入与运行镜像 SHA-256 一致但缺 Git 提交锚点 | 仓内新版模块尚未接入 FNOS 运行路径，可安全分阶段收敛 | 先比对 3 个漂移文件、冻结手改挂载，再建 `SOURCE→BUILD→IMAGE→CONTAINER` 账本（Phase 2） |

---

## 2. 分阶段整改路线（按业务阻塞与兼容风险排序）

### Phase 0（P0｜立即止血：解决正在影响使用的 2 项故障）

#### Track 0A：打通 33 条 OTOBO 技术侧通知投递闭环（解决漏通知与积压风暴）

- **受影响组件**：工作流待发通知队列数据库、OTOBO 事件桥（保持只写队列不动）、`Company Hermes` 默认档案定时任务 / 技术网关档案。
- **实施前需业务方确认（2 项）**：
  1. **消费归属与目标接收端**：选择 **(A)** 重新启用独立「技术网关档案」消费技术队列，还是 **(B)** 在当前稳定运行的默认 Hermes 档案下新增独立定时消费任务，投递至指定技术侧接收群/通道？
  2. **既有 33 条存量积压策略**：选择 **(A) 推荐** — 对切分时间点（cutoff timestamp）前的 `33` 条积压汇总生成 **1 条脱敏补发摘要** 人工核对后统一置为 `suppressed_with_digest`，新入队事件按单条正常投递；或 **(B)** 逐条限流补发（每批 ≤ 5 条、间隔退避）。
- **设计要求（幂等 + 显式 ACK 状态机）**：
  - 队列记录采用明确状态迁移：`queued` → `claimed`（带 `worker_id` 与租约超时，防止并发重复拉取）→ `delivered`（**仅在目标端返回成功回执后**写入 `delivered_at` 与脱敏 `receipt_id`）；暂态失败转 `retry_wait`（上限 N 次后进 `dead_letter` 人工告警）。
  - 幂等去重键：`dedupe_key = (source="otobo", ticket_id, event_type, event_fingerprint)`，确保定时重试或脚本重跑不重复轰炸。
- **验收证据**：
  1. 选定接收端收到 1 条受控测试技术通知，留存脱敏回执标识；
  2. 待发队列对应记录状态变为 `delivered` 且 `delivered_at`、`receipt_id` 非空；
  3. 立即重复触发消费脚本 1 次，新增投递数严格等于 `0`；
  4. 原 `33` 条存量记录按业务方确认的方案完成处置（无遗留未确认死记录），且既有项目经理队列消费不受影响。
- **回滚方法**：
  - 停用新增技术通知消费任务（或将环境变量置为 `DRY_RUN=true`），不删除队列原始记录，OTOBO 事件桥继续正常入队，零数据丢失。

#### Track 0B：修复 FNOS 现场只读 MCP `cordys_get` 详情路由

- **受影响组件**：FNOS 现场只读 Cordys MCP 服务中的 `cordys_get` 工具实现（**不改动**本仓已与原生一致的 `CordysCRMAdapter.detail_request`）。
- **变更要点**：
  1. 将请求路由由 `GET /account/get?id=...` 改为路径参数 `GET /account/get/{urllib.parse.quote(cid.strip(), safe="")}`，与原生后端及 `companyos-integration` 保持一致。
  2. 补齐空白 ID 与路径点段（`"."` / `".."`）前置拦截（与本仓 `CRM#47` 保持同一边界）。
  3. 校验 `Content-Type` / JSON 解析及业务码 `100200`；若上游返回非 JSON（如 `text/plain`）或非 `100200`，返回结构化错误信封，不再抛出裸 `JSONDecodeError`。
- **验收证据**：
  1. 通过修复后的只读 MCP `cordys_get` 查询同一可见客户，返回有效 JSON 且 `id` 与列表结果一致；
  2. 传入空白、`".."` 或不存在的 ID 时返回可解释的结构化错误，无未捕获 `JSONDecodeError`；
  3. 原有 `list` / 写入 / 审批路径只读复检正常。
- **回滚方法**：
  - 上线前保存旧版 MCP 服务文件副本并记录 SHA-256；若异常直接还原旧文件并重启只读 MCP 容器（耗时 < 1 分钟）。

---

### Phase 1（P1｜解除工作流操作卡点 + 旁路只读守卫与历史在途项目兼容）

#### Track 1A：补齐 Hermes 工作流 MCP 工具白名单

- **受影响组件**：`Company Hermes` 工作流 MCP 白名单配置、工作流服务交付物登记与豁免 API。
- **变更要点**：
  - 在白名单中新增 **交付物登记** 工具，使角色能正常履行工作流状态机已要求的交付物检查；
  - 新增 **受控豁免** 工具，强制要求填写非空 `waiver_reason` 与审批角色标识（并落审计日志），严禁无理由静默跳过交付物。
- **验收证据**：使用测试/沙箱流程完成 1 次交付物登记与 1 次带原因审计记录的豁免操作，工作流状态机正常推进。
- **回滚方法**：从白名单配置移除新增两个工具名并重载 Hermes 配置，不影响工作流数据库结构。

#### Track 1B：D2/D3 业务守卫采用「先旁路只读审计 + 历史项目豁免」平滑接入

- **受影响组件**：FNOS 只读巡检脚本（调用本仓 [`handover_delivery_service.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/handover_delivery_service.py) 与 [`maintenance_service.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/maintenance_service.py)），**暂不介入现有商机桥与工作流写路径**。
- **历史数据缺字段兼容策略（已在仓内代码落地，`HD#08–09`）**：
  1. **切分日（`legacy_cutover_date`）机制**：由业务方指定一个正式切分日；切分日前已立项的在途项目（包括当前技术执行阶段、合同编号为空的 `1` 个项目）标记 `legacy_grandfathered=True` 并附明确 `legacy_waiver_reason`，允许在工作流中继续推进。
  2. **切分日后新建项目**：不得适用 `legacy_grandfathered`（`assess_handover_for_delivery` 检测到日期晚于切分日即拒收），确保历史豁免不会演变为永久后门。
  3. **转正式维保前仍保持 Fail-Closed**：即便在途施工项目获豁免运行，其施工工单仍被自动隔离不计入售后逾期，且在补录合同与验收单前，客户维保窗口保持 `待人工核实`（绝不误判为 `ACTIVE`）。
  4. **旁路只读巡检**：通过 `run_shadow_compliance_audit` 每日输出脱敏巡检摘要（`strict_violations`、`legacy_grandfathered_projects`、`missing_contract_refs`），待 `missing_contract_refs` 清零且业务确认后再择机讨论写路径强校验。
- **验收证据**：旁路巡检脚本对脱敏导出快照运行成功，正确将 1 个在途项目归入 `legacy_grandfathered_projects` 且 `strict_violations` 为空，不对线上数据库产生任何写操作。
- **回滚方法**：停用只读旁路巡检定时任务即可，零线上副作用。

#### Track 1C：批量 CRM 审批防篡改与唯一同名客户复用回归（仓内已落地）

- 已将现场 2 笔审批拒单（提交 ≠ 获批）与 1 笔新建唯一同名复用案例抽象为 [`approval_guard.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/approval_guard.py) 与 [`test_approval_guard.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/tests/test_approval_guard.py)（`AG#01–05`）。
- 后续收敛 `companyos-integration` 审批 API 漂移文件时，直接对照该契约验证：
  - 提交与获批载荷逐字段比对不一致 → `REJECT_MISMATCH`；
  - 新建复核命中 **1** 条精确同名存量客户 → `REUSE_EXISTING`；命中 **≥ 2** 条 → `MANUAL_REVIEW_AMBIGUOUS`（严禁猜测）。

---

### Phase 2（P1–P2｜供应链与 `SOURCE → BUILD → IMAGE → CONTAINER` 来源链收敛）

- **受影响组件**：`companyos-integration` v0.1.0（工作区副本 vs. 已加载插件 3 个差异文件）、`OTOBO MCP` + 事件桥、`Workflow MCP`、`CordysCRM MCP`。
- **实施顺序**：
  1. **盘点 3 处本地漂移（优先）**：在授权 FNOS 环境比对 `companyos-integration` 存在差异的 3 个 Python 文件（工具注册、审批 API、Cordys 适配器），输出脱敏差异说明，明确哪一侧为当前生效权威版本，合并回受控 Git 仓库并冻结直接手改绑定挂载目录。
  2. **登记首批来源链账本（回填 [`PRODUCTION_READINESS.md`](PRODUCTION_READINESS.md) 清单 D1）**：
     - 第 1 批：`companyos-integration` 插件（风险最高，直接参与 CRM 审批与工具注册）；
     - 第 2 批：`OTOBO MCP`（已有构建输入与运行镜像 SHA-256 一致基础，补齐权威 Git Commit 即可闭环）及 OTOBO 事件桥；
     - 第 3 批：`CordysCRM MCP`（在 Track 0B 修复后固化版本）与 `Workflow MCP`。
- **验收证据**：每个组件具备完整的非秘密 `Git Commit → 文件/构建产物 SHA-256 → 镜像 Digest → 运行容器名` 四元组，重启容器后运行版本与登记一致。
- **回滚方法**：保留变更前容器镜像 Digest 与旧挂载目录只读快照，按 Digest 回滚重启。

---

### Phase 3（P2｜解锁 `C-TICKET-001` 与受控只读验收）

- **受影响组件**：P07 `C-TICKET-001` 契约、P05 `CordysCRMAdapter` 外层业务码适配与 `ExecutionMode.READONLY_VERIFIED` 沙箱。
- **关键取证项（需现场 Codex / 业务方配合）**：
  1. **OTOBO `GenericInterface` 脱敏字段导出（清单 B1）**：从运行中的 OTOBO v11.0.18 两个 `GenericInterface` 服务中导出脱敏操作路径、请求/响应键名、状态/优先级枚举与时间戳时区格式，用于将 [`C-TICKET-001.md`](../contracts/C-TICKET-001.md) 升级为 `VERIFIED_SCHEMA`。
  2. **CordysCRM 外层业务码与跨时间分页复测（清单 A1/A4）**：确认 `100200`/`100400` 外层 JSON 结构与 `list`/`total` 嵌套路径，以及并发新增/删除时翻页 `total` 行为。
  3. **业务规则签字（清单 B2 / C）**：由售后负责人确认正式 SLA 口径（当前现场 SLA 配置数为 `0`），由内容权利人确认 P08 存量索引与发布角色。

---

## 3. 业务方待确认决策汇总（实施门禁）

| 编号 | 关联阶段 | 待业务方确认事项 | 默认保守策略（未确认前） |
|---|---|---|---|
| **DEC-01** | Phase 0A | 技术通知消费方式（重启技术网关档案 vs. 默认档案独立任务）及目标接收端 | 保持现状不自动外发 |
| **DEC-02** | Phase 0A | 存量 `33` 条待发技术通知处置方式（推荐：合并发 1 条摘要后归档） | 冻结存量队列不批量倾泻 |
| **DEC-03** | Phase 1A | 工作流 MCP「豁免」工具的允许操作角色与强制审批条件 | 暂不开放无审计豁免 |
| **DEC-04** | Phase 1B | 历史无合同在途项目的切分日（`legacy_cutover_date`）与补录截止要求 | 仅运行只读旁路巡检，不阻断现网写入 |
| **DEC-05** | Phase 3 | 正式售后 SLA 口径（响应/解决时限、暂停与升级）及 P08 权利负责人 | 保持 `UNVERIFIED` / `HOLD_FOR_REVIEW` |

---

## 4. 后续实施回写记录表（供 Codex 上线后回填至 `ops/fnos-field-feedback`）

| 阶段 / Track | 候选 Git Commit | FNOS 实际部署版本 / 文件 SHA-256 | 现场只读/功能验收证据（脱敏） | 既有业务回归结论 | 回滚快照标识 | 状态 |
|---|---|---|---|---|---|---|
| Phase 0A（技术通知闭环） | `PENDING` | `PENDING` | `PENDING` | `PENDING` | `PENDING` | `OPEN` |
| Phase 0B（`cordys_get` 路由修复） | `PENDING` | `PENDING` | `PENDING` | `PENDING` | `PENDING` | `OPEN` |
| Phase 1A（交付物/豁免工具白名单） | `PENDING` | `PENDING` | `PENDING` | `PENDING` | `PENDING` | `OPEN` |
| Phase 1B（旁路只读审计 + 历史豁免） | `PENDING` | `PENDING` | `PENDING` | `PENDING` | `PENDING` | `OPEN` |
| Phase 2（3 漂移文件收敛 + 清单 D1） | `PENDING` | `PENDING` | `PENDING` | `PENDING` | `PENDING` | `OPEN` |
| Phase 3（`C-TICKET-001` 脱敏取证） | `PENDING` | `PENDING` | `PENDING` | `PENDING` | `PENDING` | `OPEN` |
