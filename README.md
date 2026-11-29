<div align="center">

<img src="docs/assets/hero-banner.jpg" alt="Company OS Hero Banner" width="100%" />

# Company OS

**公司业务线离线优先架构、跨项目契约治理与双轨安全编排仓库**

[![Offline CI Guardrails](https://github.com/Xoone0/company-os/actions/workflows/offline-ci.yml/badge.svg)](https://github.com/Xoone0/company-os/actions/workflows/offline-ci.yml)
![Python 3.11+](https://img.shields.io/badge/Python-3.11%20%7C%203.12-3776AB?logo=python&logoColor=white)
![Zero External Deps](https://img.shields.io/badge/Dependencies-Stdlib%20Only-10B981)
![Offline Tests](https://img.shields.io/badge/Offline%20Tests-246%20Passed%20(6%20Suites)-0EA5E9)
![Domain Scope](https://img.shields.io/badge/Domain-COMPANY%20Only-6366F1)
![Execution Lock](https://img.shields.io/badge/Default%20Mode-SYNTHETIC__OFFLINE-F59E0B)

[系统架构与数据流](docs/ARCHITECTURE.md) · [生产就绪与解阻塞清单](docs/PRODUCTION_READINESS.md) · [独立复核记录](docs/INDEPENDENT_REVIEW_LOG.md) · [顶层契约目录](contracts/README.md) · [来源与审计清单](provenance/SOURCE_HISTORY.md)

</div>

**现场反馈与规划交接**：[FNOS 现场基线、使用反馈与 Antigravity 接棒](docs/FNOS_FIELD_FEEDBACK.md) · [FNOS 分阶段整改与演进规划](docs/FNOS_REMEDIATION_PLAN.md) · [Hermes 插件来源收敛与 Track 1A 阻塞报告](docs/HERMES_PLUGIN_SOURCE_CONVERGENCE.md)。

---

## 仓库定位与核心设计原则

本仓库严格保持 **仅 `COMPANY` 公司业务单线**，以 **Python 3.11+ 标准库零外部依赖** 承载三个协同项目（`P05` / `P07` / `P08`）的自有适配器、领域编排、跨项目契约与发布门禁：

- **默认断网安全锁**：所有适配器默认注入 `OfflineTransport`，AST 静态守卫禁止业务模块导入任何网络库。
- **双轨执行模式隔离**：显式区分 `ExecutionMode.SYNTHETIC_OFFLINE`（默认离线合成）与 `ExecutionMode.READONLY_VERIFIED`（仅在全量字段通过 `require_verified_for_readonly` 且显式注入 `ReadonlyTransport` 时放行，切换脱敏溯源）。
- **Fail-Closed 人工兜底**：无显式 `Crosswalk` 客户映射、工单多版本冲突、状态/优先级缺失、超 14 天陈旧快照或未清权内容资产，一律强制转入 `ManualReview` / `待人工核实` / `HOLD_FOR_REVIEW`，绝不按名称模糊猜测或自动外发消息。
- **黄金回归基准锁定**：历史 `compatibility/` 引擎（`followup_v0.py` + `compat.py`）通过 SHA-256 校验和冻结保留，与新领域主干 `maintenance_service.py` 逐场景对照验证零漂移。

---

## 四层五域架构与 7 步业务闭环

> 详细角色职责、五域归属与 7 步状态矩阵见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

<p align="center">
  <img src="docs/assets/architecture-overview.svg" alt="Company OS 四层五域业务架构与 7 步闭环" width="100%" />
</p>

---

## 系统拓扑、跨项目契约与双轨门禁数据流

> 顶层契约总索引见 [contracts/README.md](contracts/README.md)（[`C-TICKET-001`](contracts/C-TICKET-001.md) · [`C-HANDOVER-001`](contracts/C-HANDOVER-001.md) · [`C-DELIVERY-001`](contracts/C-DELIVERY-001.md) · [`C-DELIVERABLE-001`](contracts/C-DELIVERABLE-001.md)）。

<p align="center">
  <img src="docs/assets/topology-dataflow.svg" alt="Company OS 系统拓扑、跨项目契约与双轨门禁数据流" width="100%" />
</p>

---

## 项目矩阵与接棒入口

一次任务选择一个 Project ID，按顶层文档与对应项目的 `CURRENT_STATE.md`、`NEXT_ACTIONS.md` 接续工作：

| 项目 | 覆盖业务域 | 核心可用资产 | 测试覆盖 | 接棒入口 |
|---|---|---|---|---|
| **P05 · Company Business OS** | `D1` 客户经营<br>`D2` 商务签约<br>`D3` 项目交付 | `CordysCRMAdapter`（全量分页 + `get_customer` 详情闭环 + `429/502/503` 暂态拆分）<br>`maintenance_service.py`（无 `demo_*` 绕路领域编排 + 双轨门禁）<br>`handover_delivery_service.py`（`C-HANDOVER-001`/`C-DELIVERY-001` 校验、历史在途豁免、严格旁路审计与施工工单隔离）<br>`approval_guard.py`（批量审批提交/获批一致性、目标客户绑定与完整查重守卫）<br>`deliverable_registry.py` + `workflow_ready_entry.py`（Track 1A `C-DELIVERABLE-001` 与候选 ready-only 入口 `wf_deliverable_register_ready`：10 阶段/4 角色、服务端调用者上下文、固定 `ready`、原子阶段/唯一写契约、不确定写 `MANUAL_REVIEW` 与带末端锚点 SHA-256 审计链）<br>`compatibility/`（SHA-256 锁定黄金基准） | `146 + 26 + 33`<br>（共 `205` 项） | [项目档案](projects/P05-company-business-os/PROJECT.md)<br>[当前状态](projects/P05-company-business-os/CURRENT_STATE.md)<br>[字段责任表](projects/P05-company-business-os/docs/FIELD_RESPONSIBILITY.md)<br>[下一步](projects/P05-company-business-os/NEXT_ACTIONS.md) |
| **P07 · 公司售后服务系统** | `D4` 技术服务 | `OTOBOAdapter`（`C-TICKET-001` 提供方：单斜杠 `/` 与点段拦截、URL 百分号编码、搜索/详情响应规范化、错误信封拒收、受控 ISO 时间戳开关、显式 `ManualReview` 关联护栏） | `21` 项 | [项目档案](projects/P07-after-sales-otobo/PROJECT.md)<br>[当前状态](projects/P07-after-sales-otobo/CURRENT_STATE.md)<br>[C-TICKET-001](contracts/C-TICKET-001.md)<br>[下一步](projects/P07-after-sales-otobo/NEXT_ACTIONS.md) |
| **P08 · 公司内容运营** | `D5` 知识运营 | 能碳讲座与直播五阶段内容资产登记模板（`SYNTH-P08-2026-001`）<br>`registry_validator.py`（强制 `COMPANY` 单线域、16 项字段、版本链与素材许可校验，未清权强制锁定外发门禁） | `5` 项 | [项目档案](projects/P08-company-content-operations/PROJECT.md)<br>[当前状态](projects/P08-company-content-operations/CURRENT_STATE.md)<br>[登记模板](projects/P08-company-content-operations/docs/CONTENT_ASSET_REGISTRY_TEMPLATE.md)<br>[下一步](projects/P08-company-content-operations/NEXT_ACTIONS.md) |
| **全仓离线 CI 守卫与脱敏工具** | 全仓治理 | `tests/test_repo_guardrails.py`（全仓 Markdown 相对链接 0 断链、`CONTRACT_REFERENCES.yaml` 禁用门禁、`compatibility/` SHA-256 硬锁、AST 零网络库导入与单线目录校验）<br>`tools/plugin_drift_manifest.py`（插件源码零泄漏结构差异清单） | `4 + 11`<br>（共 `15` 项） | [离线校验入口](tools/check_offline.py)<br>[CI 工作流](.github/workflows/offline-ci.yml)<br>[来源收敛报告](docs/HERMES_PLUGIN_SOURCE_CONVERGENCE.md) |

---

## 快速验证（零外部依赖）

只需 **Python 3.11+** 标准库，在仓库根目录一键运行全部 6 组测试（共 `246` 项用例）：

```bash
python -B tools/check_offline.py
```

<details>
<summary>查看仓库目录结构总览</summary>

```text
company-os/
├── .github/workflows/offline-ci.yml           # Python 3.11 / 3.12 离线 CI 矩阵
├── CONTRACT_REFERENCES.yaml                   # 跨项目契约引用与 enabled: false 生产门禁
├── docs/
│   ├── ARCHITECTURE.md                        # 四层五域架构、7 步闭环与代码数据流
│   ├── PRODUCTION_READINESS.md                # 清单 A-D 与 5 道 READONLY_VERIFIED 总门禁
│   ├── INDEPENDENT_REVIEW_LOG.md              # 独立逐行契约与代码复核记录
│   ├── FNOS_FIELD_FEEDBACK.md                 # FNOS 现场只读复测基线
│   ├── FNOS_REMEDIATION_PLAN.md               # Phase 0-3 分阶段整改规划
│   ├── HERMES_PLUGIN_SOURCE_CONVERGENCE.md    # Hermes 插件来源收敛与 Track 1A 阻塞报告
│   └── assets/                                # README 与架构图可视化资产（Banner + SVG）
├── contracts/
│   ├── README.md                              # 顶层跨项目契约索引
│   ├── C-TICKET-001.md                        # P07 -> P05 售后工单只读契约
│   ├── C-HANDOVER-001.md                      # D2 -> D3 签约交接候选契约
│   ├── C-DELIVERY-001.md                      # D3/D4 -> D1 项目交付与转维保候选契约
│   └── C-DELIVERABLE-001.md                   # Track 1A 交付物登记候选契约（豁免待 DEC-03）
├── projects/
│   ├── P05-company-business-os/               # CRM 适配、维保领域编排、D2/D3 台账与黄金基准
│   ├── P07-after-sales-otobo/                 # OTOBO 适配器与 C-TICKET-001 测试
│   └── P08-company-content-operations/        # D5 内容资产登记模板与 5 阶段门禁校验器
├── provenance/                                # 导入来源与逐文件 SHA-256 清单
├── tests/
│   ├── fixtures/                              # 明确标记 COMPANY_OS_SYNTHETIC_ONLY_V0 的合成夹具
│   ├── test_repo_guardrails.py                # 全仓链接、SHA-256、AST 零网络与单线守卫
│   └── test_plugin_drift_manifest.py          # 插件差异清单工具脱敏回归（PDM#01-11）
└── tools/
    ├── check_offline.py                       # 6 组 246 项离线测试统一入口
    └── plugin_drift_manifest.py               # Hermes 插件零泄漏差异清单工具
```

</details>

---

## 来源追溯与生产切换边界

- [导入来源](provenance/SOURCE_HISTORY.md) 与 [逐文件清单](provenance/source-imports.json) 完整记录源 Git 版本、精选范围与路径调整。
- 离线合成测试与 CI 全通 **不代表** NAS 容器、Company Hermes、CordysCRM / OTOBO 生产接口或正式 SLA 已上线；生产只读切换须按 [docs/PRODUCTION_READINESS.md](docs/PRODUCTION_READINESS.md) 完成全部 5 道 Go/No-Go 门禁后推进。
