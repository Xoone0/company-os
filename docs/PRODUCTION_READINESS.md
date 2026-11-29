# Company OS｜顶层生产就绪度与 Owner 解阻塞清单（仅 Company 域）

- 适用范围：全仓生产切换准入评估（涵盖 `P05`、`P07`、`P08` 与顶层 [`contracts/`](../contracts/README.md)）
- 关联架构：[docs/ARCHITECTURE.md](ARCHITECTURE.md)
- 原始清单基线：`Xoone0/company-os` `149ab84`
- 现场反馈分支已合入的主干基线：[`b110f49`](https://github.com/Xoone0/company-os/commit/b110f49ba805268aaaebc75ffbc4ffcd18d939f8)（PR #16）
- 严格约束：**严禁在回传材料或本代码仓中包含真实客户 PII（姓名/电话/邮箱）、API Token/Cookie/密码、生产数据库转储、内网真实地址或任何非公司业务域资料**


## 2026-11-28 现场核验补充

[FNOS 现场反馈与 Antigravity 规划交接](FNOS_FIELD_FEEDBACK.md) 记录运行版本、技术通知缺口及已修复事项。OTOBO v11.0.18 的服务配置已核对，正式 SLA 仍未配置。清单 B 的正式工单字段、枚举和映射仍需以脱敏请求与响应证据核验。

清单 A1 的现场复测确认，当前 Cordys 后端接受 `pageSize=500`、拒绝 501，现有只读 MCP 限制为 100。一轮两页、共 180 条记录的 ID 集合核对一致。清单 A4 的现场复测确认，原生客户详情使用路径参数，当前只读 MCP 的查询参数形式存在解析错误。客户详情扩展字段、跨时间分页一致性和清单 D 的权威来源链仍按下文分别取证。对应分阶段整改方案、验收标准与回滚步骤见 [FNOS 现场整改与演进规划](FNOS_REMEDIATION_PLAN.md)。

---

## 0. 回传材料脱敏自检门禁（必查）

在将任何生产接口导出、配置摘要或契约样本交由 Agent 核验前，必须逐项确认：

- [ ] 鉴权信息仅保留 **Header / 参数键名**（如 `CSRF-TOKEN`、`X-AUTH-TOKEN`），所有值替换为 `"<REDACTED>"`。
- [ ] 主机域名、内网 IP、端口与存储路径统一替换为占位符（如 `https://<crm-host>`、`nas://<service>`）。
- [ ] 示例客户名、工单标题/正文、联系人信息全部替换为虚构脱敏样本。
- [ ] 严格仅含 `COMPANY` 公司业务线材料，不含任何个人线路或私人账号内容。

---

## 1. 代码侧架构就绪度摘要（已完成离线落地）

以下代码护栏已在仓内落地并通过 `python -B tools/check_offline.py`（全仓六组共 `172` 项测试 + GitHub Actions 双版本矩阵 + 累计 `55/55` 处破坏性变异核对）：

| 就绪项 | 代码落点 | 当前状态 |
|---|---|---|
| 无 `demo_*` 绕路的干净领域编排层与 CRM 详情闭环 | [`maintenance_service.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/maintenance_service.py)、`CordysCRMAdapter.get_customer`（直连标准对象并支持详情名称补全与冲突拦截） | `PASS`（离线已验证） |
| `D2/D3` 签约交接与项目交付转维保校验层 | [`handover_delivery_service.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/handover_delivery_service.py)（校验 `C-HANDOVER-001` / `C-DELIVERY-001`，隔离施工工单并核验维保有效期） | `PASS`（离线已验证） |
| 双轨执行模式与断网安全锁 | `ExecutionMode.SYNTHETIC_OFFLINE`（默认 `OfflineTransport`）与 `ExecutionMode.READONLY_VERIFIED`（要求 `require_verified_for_readonly` + `ReadonlyTransport` + 脱敏 `readonly_verified:...` 溯源） | `PASS`（门禁已就绪，默认锁定离线） |
| 统一适配器安全边界（暂态错误、时间戳、路径与信封） | HTTP `429/502/503` → `TransientUpstreamError`；受控 ISO-8601 时间戳开关（支持至纳秒精度）；空白客户名判空；`ticket_id` 统一；单斜杠前导 `/`、点段 `"."`/`".."` 拦截、URL 编码与 OTOBO 错误信封拒收 | `PASS`（离线已验证） |
| P08 `D5` 内容资产门禁与全仓离线 CI 守卫 | [`registry_validator.py`](../projects/P08-company-content-operations/modules/content-registry/registry_validator.py)、[`test_repo_guardrails.py`](../tests/test_repo_guardrails.py)、[`.github/workflows/offline-ci.yml`](../.github/workflows/offline-ci.yml) | `PASS`（离线 + CI 守卫） |

---

## 2. 清单 A｜P05 CordysCRM 与维保业务口径确认单

对应 [`FIELD_RESPONSIBILITY.md`](../projects/P05-company-business-os/docs/FIELD_RESPONSIBILITY.md) 与 `READONLY_VERIFIED` 准入参数：

| 编号 | 待业务 Owner 确认项 | 代码当前默认/受控行为 | Owner 决定 / 脱敏证据 |
|---|---|---|---|
| **A1** | CordysCRM 真实分页行为与单页上限 | `list_all_customers` 默认单页 `20`、最大 `500` 页；翻页期间 `total` 变化或重复 ID 立即抛 `IncompleteCustomerListError` | 真实单页上限：`UNKNOWN`；翻页一致性策略：`UNKNOWN` |
| **A2** | 生产日期/时间戳格式与业务时区 | 默认严格 `YYYY-MM-DD`；已预留 `normalize_iso_timestamps=True` 与 `timestamp_tz` 受控开关 | 生产真实时间格式与标准时区（如 `UTC+08:00`）：`UNKNOWN` |
| **A3** | HTTP `429/502/503` 暂态错误重试策略 | 适配器已拆分为 `TransientUpstreamError` 并 Fail-Closed 中止；不内置隐式重试 | 调用编排层退避重试次数与告警策略：`UNKNOWN` |
| **A4** | 客户详情接口（`GET /account/get/{id}`）扩展字段 | `get_customer` 已闭环实现并支持可选 `include_customer_details=True` | 是否需从详情接口读取维保合同编号或负责人角色：`UNKNOWN` |
| **A5** | 权威 `Crosswalk`（CRM↔OTOBO 客户映射）来源 | `Crosswalk` 仅接受显式映射，未命中一律转人工复核 | 权威维护系统、同步周期与冲突裁决角色：`UNKNOWN` |
| **A6** | 14 天陈旧度阈值与 `P1/P2/P3` 业务口径 | 超过 `14` 天未更新转人工核实；高优或逾期未关闭工单标 `P1` | 是否确认为正式内部运营口径：`UNKNOWN` |
| **A7** | `evidence/crm_openapi_20261028.json` 归档核对 | 源 OpenAPI 快照未入代码仓 | 受控档案库路径与 SHA-256 摘要：`UNKNOWN` |
| **A8** | 受控只读报告 `provenance` 脱敏规范确认 | `READONLY_VERIFIED` 输出 `readonly_verified:CRM/<id> ; readonly_verified:OTOBO/<ids>` | 是否满足内部审计要求：`UNKNOWN` |

---

## 3. 清单 B｜P07 OTOBO `GenericInterface` 脱敏契约与正式 SLA 采集单

对应顶层契约 [`C-TICKET-001`](../contracts/C-TICKET-001.md) 与 [P07 BACKLOG](../projects/P07-after-sales-otobo/BACKLOG.md) 第 2、3 项：

### B1. `GenericInterface` 脱敏接口定义模板

```json
{
  "otobo_version": "UNKNOWN",
  "webservice_name": "UNKNOWN",
  "auth_header_or_param_names": ["UNKNOWN"],
  "operations": {
    "ticket_search": {
      "method": "UNKNOWN",
      "path": "UNKNOWN",
      "request_param_keys": ["UNKNOWN"],
      "response_list_key": "UNKNOWN"
    },
    "ticket_get": {
      "method": "UNKNOWN",
      "path": "UNKNOWN",
      "response_object_key": "UNKNOWN"
    }
  },
  "real_field_mapping_for_c_ticket_001": {
    "ticket_id": "UNKNOWN",
    "customer_ref": "UNKNOWN",
    "state": "UNKNOWN",
    "priority": "UNKNOWN",
    "followup_on": "UNKNOWN",
    "updated_at": "UNKNOWN"
  },
  "state_enum_to_local": {
    "UNKNOWN_SOURCE_STATE": "open | pending | closed"
  },
  "priority_enum_to_local": {
    "UNKNOWN_SOURCE_PRIORITY": "high | normal | low"
  },
  "datetime_format_and_timezone": "UNKNOWN",
  "construction_vs_after_sales_queue_rule": "UNKNOWN"
}
```

### B2. 正式售后 SLA 口径表

| 编号 | 待确认项 | 售后负责人 / Owner 填写 |
|---|---|---|
| **B2-1** | 各优先级首次响应时限与解决时限 | `UNKNOWN` |
| **B2-2** | SLA 暂停计时条件（如等待客户确认、节假日日历）与超时升级角色 | `UNKNOWN` |
| **B2-3** | 生产单工单详情响应顶层键名（对应离线合成 `normalize_get_response` 的真实映射） | `UNKNOWN` |

---

## 4. 清单 C｜P08 能碳讲座/直播权利核验与归档采集单

对应 [P08 登记模板](../projects/P08-company-content-operations/docs/CONTENT_ASSET_REGISTRY_TEMPLATE.md) 与 `D5 知识运营域`：

| 编号 | 待确认项 | 内容权利人 / Owner 填写 |
|---|---|---|
| **C1** | 存量讲座/直播批准内容索引（受控档案路径或登记号，不含未授权原件） | `UNKNOWN` |
| **C2** | 内容运营负责角色、权利审核角色与技术合规把关角色 | `UNKNOWN` |
| **C3** | 企业官方直播/发布渠道清单与对外发布审批门禁 | `UNKNOWN` |
| **C4** | `D5 知识运营域`（Wiki.js / 档案库）正式归档路径 | `UNKNOWN` |
| **C5** | 自有内容辅助工具源码位置、许可及与 P01 AI PPT 的隔离边界 | `UNKNOWN` |

---

## 5. 清单 D｜受控基础设施部署来源链与 D2/D3 源系统准入单

### D1. 非秘密部署来源链（`SOURCE → BUILD → IMAGE → CONTAINER`）

| 组件 | 受权源码仓库与 Commit (`SOURCE`) | 构建方式 (`BUILD`) | 镜像标识/Digest (`IMAGE`) | 运行容器角色 (`CONTAINER`) | 维护角色 |
|---|---|---|---|---|---|
| CordysCRM | `UNKNOWN` | `UNKNOWN` | `UNKNOWN` | `UNKNOWN` | `UNKNOWN` |
| OTOBO（Web/Daemon/DB/Redis/ES） | `UNKNOWN` | `UNKNOWN` | `UNKNOWN` | `UNKNOWN` | `UNKNOWN` |
| Wiki.js（含自有扩展） | `UNKNOWN` | `UNKNOWN` | `UNKNOWN` | `UNKNOWN` | `UNKNOWN` |
| Company Hermes / 企业 Skills | [companyos-integration 运行源码归档](../ops/fnos/companyos-integration/README.md) 供独立复核，其他 Skills 待核对 | 当前插件使用源码挂载，受控构建与发布待验证 | [现网镜像 ID 与逐文件 SHA-256](../ops/fnos/companyos-integration/source-baseline.json) | 镜像隔离验证通过，现场发布链待核对 | Company Hermes 维护方 |

### D2. `D2/D3` 顶层候选契约真实源系统归属

| 业务域 | 顶层契约 | 真实承载系统 | 脱敏字段字典状态 |
|---|---|---|---|
| `D2 商务签约域` | [`C-HANDOVER-001`](../contracts/C-HANDOVER-001.md) | `UNKNOWN` | `UNKNOWN` |
| `D3 项目交付域` | [`C-DELIVERY-001`](../contracts/C-DELIVERY-001.md) | `UNKNOWN` | `UNKNOWN` |

---

## 6. 启用 `READONLY_VERIFIED` 生产只读切换总门禁（Go / No-Go）

在以下 5 项门禁全部达成 `PASS` 前，仓库保持 `ExecutionMode.SYNTHETIC_OFFLINE` 与 `OfflineTransport` 默认断网锁，**禁止将 `OTOBO_FIELD_STATUS` 或 `CROSS_SYSTEM_MAPPING_STATUS` 静态改写为 `VERIFIED_SCHEMA`**：

1. [x] **基线独立契约与代码复核完成**：独立只读 Subagent 已完成对 `6a131a9` 顶层 `docs/`、`contracts/`、`maintenance_service.py`、P07 适配器与 P08 模板的逐行复核并归档于 [INDEPENDENT_REVIEW_LOG.md](INDEPENDENT_REVIEW_LOG.md)（后续新增模块按同等标准持续复核）。
2. [ ] **CordysCRM 与维保规则签字确认**：清单 A（`A1–A8`）由业务 Owner 回填脱敏决定，并在受控只读沙箱验证分页与时区配置。
3. [ ] **OTOBO 脱敏契约与 SLA 核验完成**：清单 B（`B1`、`B2`）取证完成，[`C-TICKET-001`](../contracts/C-TICKET-001.md) 从 `v0.1-candidate` 升级为已核验只读契约并锁定 `CONTRACT_REFERENCES.yaml` 校验和。
4. [ ] **显式 `Crosswalk` 治理落地**：权威客户映射源、变更审计与 `ManualReview` 人工兜底流程明确到岗。
5. [ ] **基础设施来源链可追溯**：清单 D1 的 `SOURCE → BUILD → IMAGE → CONTAINER` 非秘密证据核对无误，且通过单线（仅 `Company` 域）合规检查。
