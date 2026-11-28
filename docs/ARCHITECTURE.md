# Company OS｜顶层业务架构与代码数据流（仅 Company 域）

- 适用范围：全仓顶层架构（协同 `P05 Company Business OS`、`P07 公司售后服务系统`、`P08 公司内容运营`）
- 域边界：**严格保持仅 `COMPANY` 公司业务单线**；不含任何非公司业务线路内容，不记录任何自然人姓名、亲属关系、私人社交账号或生产秘密
- 基线输入：`Xoone0/company-os` `149ab84`
- 性质：顶层架构与代码边界规范。其中离线领域编排、D2/D3 契约校验、P08 资产门禁、适配器护栏与双轨安全门禁已由本地六组共 `172` 项测试验证，并通过独立复核（见 [INDEPENDENT_REVIEW_LOG.md](INDEPENDENT_REVIEW_LOG.md)）；**不代表 NAS 容器、`Company Hermes` 自动编排、`CordysCRM`/`OTOBO` 生产接口或正式 SLA 已在生产环境上线**

---

## 1. 四层五域架构总览图

<p align="center">
  <img src="assets/architecture-overview.svg" alt="Company OS 四层五域架构与 7 步业务闭环图" width="100%" />
</p>

```text
+---------------------------------------------------------------------------------------+
| 第一层：角色协同入口层（标准职能角色标识，严格脱敏）                                  |
|   [Sales Agent]                 [Project Agent]               [Technical Agent]       |
|   商机跟进 / 报价谈判 / 签约    项目运营 / 任务调度 / 交付协调  施工执行 / 售后工单   |
+-------------------------------------------+-------------------------------------------+
                                            |
                                            v
+---------------------------------------------------------------------------------------+
| 第二层：公司 AI 调度中枢（Company Hermes）                                            |
|   统一接入 · 流程编排 · 权限与模式门禁 · 事件驱动 · 进度跟踪 · 异常升级人工复核       |
+-------------------------------------------+-------------------------------------------+
                                            |
                                            v
+---------------------------------------------------------------------------------------+
| 第三层：五域业务数据底座（D1–D5）                                                     |
|   D1 客户经营域   | D2 商务签约域   | D3 项目交付域   | D4 技术服务域 | D5 知识运营域 |
|   客户档案        | 报价方案        | 项目计划        | 施工管理      | 技术文档      |
|   客户跟进        | 合同管理        | 任务分配        | 技术支持      | SOP 手册      |
|   商机管理        | 审批与交接      | 进度与验收      | 售后工单      | 讲座/案例归档 |
|   (Sales/Project) | (Sales)         | (Project)       | (Technical)   | (全员)        |
+-------------------------------------------+-------------------------------------------+
                                            |
                                            v
+---------------------------------------------------------------------------------------+
| 第四层：业务应用与受控基础设施层                                                      |
|   CordysCRM       | OTOBO           | Wiki.js         | 文件/项目资料 | 数据库 & 备份 |
|   (客户主数据)    | (工单与服务)    | (企业知识库)    | (受控档案库)  | (NAS/持久化)  |
+---------------------------------------------------------------------------------------+
```

### 1.1 三角色协同职责表

| 角色标识 | 核心职能范围 | 主导业务域 | 关键契约交接 | Fail-Closed 异常处理原则 |
|---|---|---|---|---|
| `Sales Agent` | 签约前客户经营、商机跟进、报价与合同签署 | `D1`（前期）、`D2` | 经 [`C-HANDOVER-001`](../contracts/C-HANDOVER-001.md) 向 `Project Agent` 发起签约交接 | 客户 ID 缺失或合同未签署时禁止立项，转人工核实 |
| `Project Agent` | 存续期客户服务、项目计划、施工派单、验收转维保协调 | `D1`（存续期）、`D3` | 接收 `C-HANDOVER-001`；经 [`C-DELIVERY-001`](../contracts/C-DELIVERY-001.md) 协同施工与验收转维保 | 跨系统客户关联无显式 `Crosswalk` 或缺少验收依据时转人工复核 |
| `Technical Agent` | 现场施工执行、技术支持、售后维保工单处理与技术合规把关 | `D4`（协同 `D5`） | 经 [`C-TICKET-001`](../contracts/C-TICKET-001.md) 提供只读工单快照，供维保跟进优先级编排 | 工单状态/优先级未知、多版本冲突或数据超期（>14 天）时转人工核实 |

### 1.2 五域底座与仓内资产映射

| 业务域 | 底层系统 | 仓内归属项目与模块 | 关联顶层契约 | 当前就绪状态 |
|---|---|---|---|---|
| **D1 客户经营域** | CordysCRM | **P05** [`crm_adapter.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/adapters/crm_adapter.py)（含 `list_all_customers` 与 `get_customer` 闭环）、[`maintenance_service.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/maintenance_service.py) | `C-HANDOVER-001`、`C-TICKET-001` | 客户列表/详情闭环、暂态错误分流与维保编排 `PASS`；真实 CRM 分页上限待核验（`OPEN`） |
| **D2 商务签约域** | CordysCRM / 合同档案 | **P05** [`handover_delivery_service.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/handover_delivery_service.py) | [`C-HANDOVER-001`](../contracts/C-HANDOVER-001.md) | 离线签约交接校验与立项门禁 `PASS`；真实合同系统字段 `UNKNOWN`（`OPEN`） |
| **D3 项目交付域** | 项目档案 / OTOBO / Wiki.js | **P05** [`handover_delivery_service.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/handover_delivery_service.py) | [`C-DELIVERY-001`](../contracts/C-DELIVERY-001.md) | 离线交付台账、施工工单隔离与维保有效期准入 `PASS`；真实交付系统 `UNKNOWN`（`OPEN`） |
| **D4 技术服务域** | OTOBO | **P07** [`otobo_adapter.py`](../projects/P07-after-sales-otobo/modules/otobo-adapter/otobo_adapter.py)；**P05** `maintenance_service.py` | [`C-TICKET-001`](../contracts/C-TICKET-001.md) | P07 搜索/详情请求与响应规范化、URL 编码、错误信封拦截与 P05 领域直连编排 `PASS`；生产 `GenericInterface` 与正式 SLA `BLOCKED` |
| **D5 知识运营域** | Wiki.js / 受控档案库 | **P08** [`registry_validator.py`](../projects/P08-company-content-operations/modules/content-registry/registry_validator.py)、[`CONTENT_ASSET_REGISTRY_TEMPLATE.md`](../projects/P08-company-content-operations/docs/CONTENT_ASSET_REGISTRY_TEMPLATE.md)；**P05** Wiki.js 扩展 | — | P08 五阶段登记门禁模块与合成校验 `PASS`；存量内容许可与 Wiki.js 扩展来源 `BLOCKED` |

---

## 2. 公司业务 7 步闭环状态表

```text
[1. 商机跟进] ──(C-HANDOVER-001)──> [2. 签约交接] ──> [3. 项目运营] ──> [4. 施工执行]
  Sales / D1                         Sales->Project     Project / D3      Technical / D4
                                                                                │
[7. 归档总结] <──(P08 / Wiki.js)─── [6. 售后维护] <──(C-DELIVERY-001)── [5. 验收交付]
  全员 / D5                          P05+P07 C-TICKET-001                 Project+Tech / D3,D4
```

| 闭环步骤 | 主责角色 | 涉及业务域与底层系统 | 顶层契约 / 模板 | 仓内代码与文档状态 | 生产核验状态 |
|---|---|---|---|---|---|
| **1. 商机跟进** | `Sales Agent` | `D1`（CordysCRM） | — | `CordysCRMAdapter` 已覆盖客户列表与详情读取闭环；商机专用字段未入仓 | `OPEN`（商机 schema `UNKNOWN`） |
| **2. 签约交接** | `Sales Agent` → `Project Agent` | `D1`、`D2` → `D3` | [`C-HANDOVER-001`](../contracts/C-HANDOVER-001.md) | `handover_delivery_service.py` 已实现离线校验与立项准入（拦截未签署、未来日期与非标准角色） | `OPEN`（生产合同字段 `UNKNOWN`） |
| **3. 项目运营** | `Project Agent` | `D3`（项目资料 / 工单） | [`C-DELIVERY-001`](../contracts/C-DELIVERY-001.md) | `DeliveryLedger` 已实现跨契约客户一致性检查与交付阶段状态追踪 | `OPEN`（真实承载系统 `UNKNOWN`） |
| **4. 施工执行** | `Technical Agent` | `D4`（OTOBO / 施工记录） | [`C-DELIVERY-001`](../contracts/C-DELIVERY-001.md) | `maintenance_service.py` 已实现 `construction_ticket_refs` 施工工单自动隔离（不误判售后逾期） | `BLOCKED`（OTOBO 队列规则待管理员确认） |
| **5. 验收交付** | `Project Agent` 协同 `Technical Agent` | `D3`、`D4` → `D1` | [`C-DELIVERY-001`](../contracts/C-DELIVERY-001.md) | `DeliveryLedger` 已实现验收单与维保有效期（`ACTIVE`/`EXPIRED`/`NOT_STARTED`/`UNVERIFIED`）转维保衔接 | `OPEN`（生产验收单字段 `UNKNOWN`） |
| **6. 售后维护** | `Technical Agent` 协同 `Project Agent` | `D1` + `D4`（CordysCRM + OTOBO） | [`C-TICKET-001`](../contracts/C-TICKET-001.md) | **核心闭环**：`CordysCRMAdapter` + `OTOBOAdapter` + `Crosswalk` (+ 可选 `DeliveryLedger` / `CustomerDetail`) 直连 `maintenance_service.py` 输出优先级清单 | `BLOCKED`（生产 `GenericInterface` 与正式 SLA 待核验） |
| **7. 归档总结** | 全员 | `D5`（Wiki.js + 受控档案库） | [P08 登记模板](../projects/P08-company-content-operations/docs/CONTENT_ASSET_REGISTRY_TEMPLATE.md) | P08 `registry_validator.py` 已实现五阶段校验；未清权时强制 `review_decision=HOLD_FOR_REVIEW` 且 `external_publish_state=BLOCKED_PENDING_RIGHTS_REVIEW` | `BLOCKED`（Wiki.js 路径与存量权利待核验） |

---

## 3. 代码数据流图（标准领域编排主干 vs 历史黄金基准）

为消除历史上先把标准对象退化回 `demo_*` 字典再动态加载旧脚本的二次绕路，P05 现采用 **`maintenance_service.py` 标准领域编排主干**，同时完整保留 `compatibility/` 作为不可变黄金回归基准：

<p align="center">
  <img src="assets/topology-dataflow.svg" alt="Company OS 系统拓扑与双轨门禁数据流图" width="100%" />
</p>

```text
===========================================================================================
A. 标准领域编排主干（推荐路径，无 demo_* 中间 DTO 绕路）
===========================================================================================

  [CordysCRM 响应 / Transport]                   [OTOBO 搜索响应 / C-TICKET-001]
               │                                                │
               ▼                                                ▼
   P05 CordysCRMAdapter                             P07 OTOBOAdapter
   - 空白客户名统一判空 -> None                     - get_request 强制前导 "/" + URL 编码
   - HTTP 429/502/503 -> TransientUpstreamError     - 可选受控 ISO 时间戳归一化开关
   - HTTP 其他非 200  -> ContractDriftError                     │
               │                                                │
               ▼                                                ▼
         CustomerPage                                     list[Ticket]
   (items: list[CustomerSummary],                   (ticket_id, customer_ref, state,
    total, source)                                   priority, followup_on, updated_at)
               │                                                │
               +───────────────────────┬────────────────────────+
                                       │
                         显式 Crosswalk + ExecutionMode
                 (SYNTHETIC_OFFLINE 默认 / READONLY_VERIFIED 受控放行)
                                       │
                                       ▼
                 P05 maintenance_service.py（干净领域编排层）
                 - ExecutionMode 门禁 + require_verified_for_readonly
                 - 受控 ISO 时间戳解析（默认仅 YYYY-MM-DD，可配置开启）
                 - 同工单多版本去重/冲突隔离、14 天陈旧度、P1/P2/P3/待人工核实
                                       │
                                       ▼
                               MaintenanceReport
                 -> followup_list.csv / followup_list.md
                 -> unmatched_tickets.json / mapping_evidence.json

===========================================================================================
B. 历史黄金基准对照路径（冻结保留于 compatibility/，仅供回归对照测试，不修改）
===========================================================================================

  CustomerPage + list[Ticket] ──> compat_bridge.py (转译 demo_* 合成信封)
                                        │
                                        ▼
                       compatibility/compat.py ──> compatibility/followup_v0.py
```

---

## 4. 双轨执行模式与适配器安全边界

1. **`ExecutionMode.SYNTHETIC_OFFLINE`（默认模式）**：
   - `CordysCRMAdapter()` 默认绑定 [`OfflineTransport`](../projects/P05-company-business-os/modules/cordyscrm-integration/adapters/transport.py)，任何未显式注入离线夹具/Mock 的调用立即抛出 `OfflineNetworkDisabled` 断网安全锁。
   - 仅接受 `synthetic_fixture` / `offline_transport` 来源的数据与合成 `Crosswalk`，报告 `provenance` 固定标记为 `synthetic:CRM/<id> ; synthetic:OTOBO/<ticket_ids>`。
2. **`ExecutionMode.READONLY_VERIFIED`（受控只读预留模式）**：
   - 必须同时满足三道 Fail-Closed 门禁才放行：
     1. **字段契约全量核验**：`require_verified_for_readonly` 对 `CRM_FIELD_STATUS`、`OTOBO_FIELD_STATUS`（统一使用 `ticket_id`）及 `crosswalk.customer_link` 全部校验为 `VERIFIED_SCHEMA`（当前仓库默认仍为 `UNVERIFIED`，默认调用即抛 `UnverifiedFieldError`）。
     2. **显式只读传输注入**：必须注入精确类型的 `ReadonlyTransport`（仅放行无请求体的 `GET /...` 与白名单只读查询 `POST /account/page`，拦截一切 `PUT`/`PATCH`/`DELETE` 及非白名单写入路径，且审计日志绝不记录鉴权 Header 值）。
     3. **来源一致性**：`CustomerPage.source` 必须为 `readonly_transport`（且拒绝携带 `_fixture_marker` 的合成载荷），`Crosswalk.source` 必须为 `readonly_verified`。
   - 放行后，报告溯源列自动切换为脱敏标识格式：`readonly_verified:CRM/<id> ; readonly_verified:OTOBO/<ticket_ids>`（不含客户名称、主机地址或凭据）。
3. **统一适配器边界规范**：
   - **暂态错误拆分**：HTTP `429` / `502` / `503` 抛出 `TransientUpstreamError(TransportError)`，与接口结构变化导致的 `ContractDriftError(ValueError)` 严格区分；翻页中途遇到暂态错误同样立即中止，不返回残缺列表。
   - **受控 ISO 时间戳归一化**：默认仅接受严格 `YYYY-MM-DD`；显式开启 `normalize_iso_timestamps=True` 时支持标准 ISO-8601 时间戳，且在指定 `timestamp_tz` 时对带偏移时间戳转换时区、对无时区时间戳保持 Fail-Closed 转人工核实。
   - **纯空白客户名判空**：`""`、`"   "`、`"\t\n"` 等纯空白客户名在 `CordysCRMAdapter`、桥接层与 `maintenance_service.py` 统一归一化为 `None`（报告展示 `[未提供名称]`）。
   - **请求路径安全编码**：`CordysCRMAdapter.detail_request` 与 `OTOBOAdapter.get_request` 统一强制前导 `"/"` 校验，并使用 `urllib.parse.quote(..., safe="")` 对路径参数执行百分号编码，阻断路径穿越与查询串注入。

---

## 5. 相关权威入口

- 顶层生产就绪与解阻塞清单：[PRODUCTION_READINESS.md](PRODUCTION_READINESS.md)
- 顶层跨项目契约目录：[contracts/README.md](../contracts/README.md)（[`C-TICKET-001`](../contracts/C-TICKET-001.md) · [`C-HANDOVER-001`](../contracts/C-HANDOVER-001.md) · [`C-DELIVERY-001`](../contracts/C-DELIVERY-001.md)）
- 子项目档案：[P05](../projects/P05-company-business-os/PROJECT.md) · [P07](../projects/P07-after-sales-otobo/PROJECT.md) · [P08](../projects/P08-company-content-operations/PROJECT.md)
