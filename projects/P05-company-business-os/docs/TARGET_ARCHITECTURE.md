# P05｜公司业务线短期目标架构与五域映射（Company 域）

- 适用项目：P05（协同 P07、P08）
- 域边界：仅限 `COMPANY` 域（公司业务线）；**严格排除个人成长线（Person 域）及任何自然人/亲属身份信息**
- 输入版本：company-os `02e1bbb`
- 性质：**短期目标架构蓝图（规划态）**。用于对齐角色入口、Company Hermes 调度中枢、五域数据底座与底层系统的职责边界；**不代表 NAS 部署、Company Hermes 自动编排、CordysCRM/OTOBO 真实接口或正式 SLA 已在生产环境上线**
- 状态：待独立复核

---

## 1. 架构分层总览（仅公司业务线）

```text
+-----------------------------------------------------------------------------------+
| 1. 角色协同入口层（脱敏角色标识，不含自然人/亲属信息）                            |
|    [Sales Agent]                [Project Agent]              [Technical Agent]    |
|    签约前客户经营/商务谈判/签约  客户服务/项目调度/全过程管理  施工执行/售后服务/安全|
+-----------------------------------------+-----------------------------------------+
                                          |
                                          v
+-----------------------------------------------------------------------------------+
| 2. 公司 AI 调度中枢（Company Hermes）                                             |
|    统一接入 · 智能调度 · 业务协同 · 异常升级（人工复核兜底）                      |
|    能力项：流程编排 | 权限控制 | 事件驱动 | 进度跟踪 | 数据汇总 | 智能通知        |
+-----------------------------------------+-----------------------------------------+
                                          |
                                          v
+-----------------------------------------------------------------------------------+
| 3. 五域业务系统（业务数据底座 D1–D5）                                             |
|    D1 客户经营域   | D2 商务签约域   | D3 项目交付域   | D4 技术服务域 | D5 知识运营域|
|    客户档案        | 报价方案        | 项目计划        | 施工管理      | 技术文档    |
|    客户跟进        | 合同管理        | 任务分配        | 技术支持      | SOP 手册    |
|    商机管理        | 审批流程        | 进度跟踪        | 售后工单      | 案例库      |
|    (Sales->Project)| (Sales)         | (Project)       | (Technical)   | (全员)      |
+-----------------------------------------+-----------------------------------------+
                                          |
                                          v
+-----------------------------------------------------------------------------------+
| 4. 业务应用与基础设施层                                                           |
|    CordysCRM       | OTOBO           | Wiki.js         | 文件/项目资料 | 数据库&备份 |
|    (客户管理)      | (服务工单)      | (知识库)        | (档案管理)    | (数据安全)  |
+-----------------------------------------------------------------------------------+
```

---

## 2. 三角色 Agent 职责与协同边界（脱敏规范）

为遵守仓库 `Company` / `Person` 域隔离约定，架构图中的组织成员在代码仓内一律映射为标准业务角色标识，不记录自然人姓名、亲属称谓或个人聊天账号：

| 角色标识 | 核心职能范围 | 主导业务域 | 关键交接与协同关系 | 异常处理原则 |
|---|---|---|---|---|
| `Sales Agent`<br>（销售/商务角色） | 签约前客户经营、商机跟进、商务谈判、报价与合同签约 | `D1 客户经营域`（前期）<br>`D2 商务签约域` | 签约完成后将客户档案与合同交接给 `Project Agent`（`Sales → Project`） | 客户标识缺失或合同状态不明时禁止自动流转，转人工确认 |
| `Project Agent`<br>（项目/运营角色） | 客户服务、项目计划与调度、任务分配、验收交付协调、全过程管理 | `D1 客户经营域`（存续期）<br>`D3 项目交付域` | 接收 `Sales Agent` 签约交接；向 `Technical Agent` 派发施工与售后任务并协调验收 | 跨系统客户关联（CRM↔OTOBO）无显式对应表时转人工复核 |
| `Technical Agent`<br>（技术/售后角色） | 现场施工执行、技术支持、售后服务与维保工单处理、技术安全把关 | `D4 技术服务域` | 执行 `Project Agent` 调度的施工与售后任务，反馈工单状态与跟进日期 | 工单状态未知、优先级缺失、多版本冲突或数据超期时转人工核实 |

---

## 3. Company Hermes 调度中枢能力与仓内现状对照

| 中枢能力项 | 目标职责（规划态） | 仓内当前离线资产映射 | 当前状态与生产核验情况 |
|---|---|---|---|
| **流程编排** | 串联从商机、签约、交付到售后、归档的跨角色流转 | 仅售后维保环节有离线计算流程（`compat_bridge.py` → `compat.py` → `followup_v0.py`） | `OPEN`（Company Hermes 受权来源与生产编排契约 `UNKNOWN`） |
| **权限控制** | 按角色（Sales / Project / Technical）与域边界隔离数据访问 | 代码层含合成来源门禁（`NonSyntheticSourceError`）与离线网络阻断（`OfflineNetworkDisabled`） | `OPEN`（生产 RBAC 与认证机制 `UNKNOWN`） |
| **事件驱动** | 签约交接、工单状态变更、到期提醒触发下游动作 | 尚无事件总线或定时触发；`followup_v0.py` 明确声明无定时任务或自动消息发送 | `OPEN`（未实现，需 owner 授权设计） |
| **进度跟踪** | 跟踪项目交付节点（D3）与售后跟进状态（D4） | 售后维保跟进日期与 14 天陈旧度检查已在 `followup_v0.py` 离线实现 | `PARTIAL`（仅限离线合成维保跟进，D3 项目进度未入仓） |
| **数据汇总** | 汇总 CordysCRM 客户与 OTOBO 工单生成优先级报告 | `build_report_from_crm` / `build_report_from_adapter`（含 `otobo_tickets_to_compat_payload` 候选 `C-TICKET-001` 离线桥接）输出 Markdown、CSV 与审计证据 | `PASS`（仅限离线合成数据，全仓 139 项测试通过；真实数据路径未设计） |
| **智能通知与异常升级** | 正常事项按优先级提示负责人，异常/冲突事项强制升级人工复核 | `followup_v0.py` 输出 `P1/P2/P3/待人工核实` 及 `unmatched_tickets.json`；P07 输出 `ManualReview` | `PASS`（离线分流规则已验证；禁止自动外发客户消息） |

---

## 4. 五域业务系统（D1–D5）与本仓项目（P05 / P07 / P08）映射

| 业务域 | 子模块 | 负责角色 | 底层应用与设施 | 本仓对应项目与模块 | 当前状态 |
|---|---|---|---|---|---|
| **D1 客户经营域** | 客户档案、客户跟进、商机管理 | `Sales Agent` → `Project Agent` | CordysCRM | **P05** `modules/cordyscrm-integration/`（`crm_adapter.py` 客户列表全量分页与详情描述、`followup_v0.py` 维保跟进） | 客户列表/详情离线适配与维保跟进 `PASS`；商机管理与真实 CRM 分页未验证（`OPEN`） |
| **D2 商务签约域** | 报价方案、合同管理、审批流程 | `Sales Agent` | CordysCRM / 文件档案 | **P05**（候选契约 `C-HANDOVER-001` 见 [D2_D3_CONTRACT_CANDIDATES.md](D2_D3_CONTRACT_CANDIDATES.md)；`followup_v0.py` 仍标注“维保合同有效性未提供”） | 离线候选契约草案已立项（待复核），生产 schema `UNKNOWN`（`OPEN`） |
| **D3 项目交付域** | 项目计划、任务分配、进度跟踪 | `Project Agent` | 文件/项目资料 / OTOBO / Wiki.js | **P05**（候选契约 `C-DELIVERY-001` 见 [D2_D3_CONTRACT_CANDIDATES.md](D2_D3_CONTRACT_CANDIDATES.md)） | 离线候选契约草案已立项（待复核），真实承载系统与生产字段 `UNKNOWN`（`OPEN`） |
| **D4 技术服务域** | 施工管理、技术支持、售后工单 | `Technical Agent` | OTOBO 服务工单 | **P07** `modules/otobo-adapter/`（`otobo_adapter.py` + 候选 `C-TICKET-001`）<br>**P05** `adapters/compat_bridge.py` + `compatibility/`（跨系统工单离线桥接与维保优先级） | 离线 OTOBO 适配器 18 项测试 `PASS`（`OTOBO#14–31`），P05 离线桥接 6 项测试 `PASS`（`BR#22–27`）；真实 `GenericInterface` 契约与正式 SLA `BLOCKED` / `UNKNOWN` |
| **D5 知识运营域** | 技术文档、SOP 手册、案例库、能碳讲座与直播归档 | 全员 | Wiki.js 知识库 / 文件档案 | **P05**（Wiki.js 自有扩展，见 `BACKLOG` 第 3 项）<br>**P08** `projects/P08-company-content-operations/`（内容资产登记与归档） | P05 Wiki.js 扩展来源 `BLOCKED`；P08 五阶段资产登记模板草案已建立（`company-os#9`，待独立复核与权利人确认） |

**底层基础设施补充边界**：
- **文件/项目资料（档案管理）** 与 **数据库 & 备份（数据安全）**：运行于受控基础设施（如 NAS），其真实构建、镜像、容器来源链与备份配置属于 P05 `BACKLOG` 第 4 项（`BLOCKED`，`SOURCE → BUILD → IMAGE → CONTAINER` 证据待补，采集模板见 [PRODUCTION_UNBLOCKING_CHECKLIST.md](PRODUCTION_UNBLOCKING_CHECKLIST.md) 清单 D），任何生产数据库转储、真实项目文件与备份凭据均不得进入本代码仓。

---

## 5. 公司业务主流程（7 步闭环）与跨系统契约节点

```text
[1. 商机跟进] ──> [2. 签约交接] ──> [3. 项目运营] ──> [4. 施工执行] ──> [5. 验收交付] ──> [6. 售后维护] ──> [7. 归档总结]
 (Sales Agent)    (Sales->Project)  (Project 主导)   (Technical)      (Project 协调)   (Technical)       (全员)
      │                 │                 │                │                │                │                │
      ▼                 ▼                 ▼                ▼                ▼                ▼                ▼
   D1 商机           D1/D2 合同        D3 项目计划      D4 施工任务      D3/D4 验收单    D1+D4 维保跟进   D5 Wiki.js/档案
 (CordysCRM)       (CordysCRM)       (项目资料/工单)     (OTOBO)        (项目资料/OTOBO) (CRM + OTOBO)   (Wiki.js + P08)
```

| 流程步骤 | 负责角色 | 涉及业务域与底层系统 | 仓内当前覆盖情况与待建契约 |
|---|---|---|---|
| **1. 商机跟进** | `Sales Agent` | `D1`（CordysCRM） | 客户基础列表/详情已由 `CordysCRMAdapter` 覆盖；商机字段未入仓（`UNKNOWN`） |
| **2. 签约交接** | `Sales Agent` → `Project Agent` | `D1`、`D2` → `D3`（CordysCRM / 合同档案） | 已起草离线候选契约 [`C-HANDOVER-001`](D2_D3_CONTRACT_CANDIDATES.md)（禁止无已签合同依据进入交付）；生产字段 `UNKNOWN` |
| **3. 项目运营** | `Project Agent` 主导 | `D3`（项目资料 / 任务分配） | 已起草离线候选契约 [`C-DELIVERY-001`](D2_D3_CONTRACT_CANDIDATES.md) 交付阶段结构；真实承载系统 `UNKNOWN` |
| **4. 施工执行** | `Technical Agent` | `D4`（OTOBO / 施工记录） | 待确认施工工单与售后工单在 OTOBO 中的队列/类型区分（见 [生产解阻塞清单](PRODUCTION_UNBLOCKING_CHECKLIST.md) 清单 B） |
| **5. 验收交付** | `Project Agent` 协调 | `D3`、`D4` → `D1` | 已在 [`C-DELIVERY-001`](D2_D3_CONTRACT_CANDIDATES.md) 定义验收单与维保有效期准入护栏；真实字段 `UNKNOWN` |
| **6. 售后维护** | `Technical Agent`（协同 `Project Agent`） | `D1` + `D4`（CordysCRM + OTOBO） | **当前仓内核心已覆盖环节**：经显式 `crosswalk` 关联 CRM 客户与 OTOBO 工单，由 `followup_v0.py` 生成跟进优先级清单（候选契约 `C-TICKET-001`） |
| **7. 归档总结** | 全员 | `D5`（Wiki.js 知识库 + 文件档案 + P08） | 技术文档/SOP/案例库归入 Wiki.js（P05 `BACKLOG` #3）；讲座/直播内容归档由 P08 资产登记模板承载（P08 `BACKLOG` #1） |

---

## 6. 双线路隔离护栏（禁止混入个人成长线）

1. **严格单线范围**：本仓库（`company-os`）仅服务于**公司业务线（Company 域）**。架构图右侧的**个人成长线（个人日常 OS、Personal Hermes、个人多端入口、个人学习/任务/项目/财富/健康/生活/笔记模块及个人独立数据存储空间）完全不在本仓范围内**，不得在本仓创建任何个人线路代码、目录、Skill 或配置。
2. **身份与隐私脱敏**：公司业务线中的角色协同仅使用 `Sales Agent`、`Project Agent`、`Technical Agent` 等职能标识，不写入具体家庭关系、个人姓名、微信号或头像素材。
3. **离线与生产边界**：本架构文档仅作为模块划分与契约对齐的规划依据。在取得业务 owner 对真实接口、跨系统对应表和 NAS 部署来源链（`SOURCE → BUILD → IMAGE → CONTAINER`）的正式核验前，所有适配器保持默认离线（`OfflineTransport`）与合成标记校验（`COMPANY_OS_SYNTHETIC_ONLY_V0`）。
