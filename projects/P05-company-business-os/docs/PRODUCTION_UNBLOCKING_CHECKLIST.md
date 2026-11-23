# Company OS｜生产切换解阻塞与 Owner 证据采集清单（仅 Company 域）

- 适用范围：P05（`D1–D3` / 基础设施）、P07（`D4` OTOBO / SLA）、P08（`D5` 内容运营）
- 输入版本：company-os `f5e2e31`
- 用途：将全仓所有 `BLOCKED` / `OPEN` 阻塞项整理为**可直接填写回传的脱敏采集单**，用于解锁生产契约核验与受控上线准备。
- 严格约束：**严禁在回传材料或代码仓中包含真实客户 PII（姓名/电话/邮箱）、API Token/密码/Cookie、生产数据库转储、或任何个人成长线（Person 域）资料**。

---

## 0. 回传前脱敏自检门禁（必查）

在把任何系统导出的文档、截图摘要或 JSON 交给 Agent 导入前，请确认：

- [ ] 所有鉴权字段只保留 **Header / 参数名称**（如 `CSRF-TOKEN`、`X-AUTH-TOKEN`），值统一替换为 `"<REDACTED>"`。
- [ ] 所有主机地址、内网 IP、端口、数据库连接串统一替换为占位符（如 `https://<crm-host>`、`nas://<service-name>`）。
- [ ] 示例客户名、工单正文、联系人姓名/手机号/邮箱全部替换为虚构脱敏样例。
- [ ] 不包含个人成长线（`Person` 域）、个人账号、亲属称谓或私人笔记。

---

## 清单 A｜P05 CordysCRM 与维保业务规则拍板单

对应 [FIELD_RESPONSIBILITY.md](FIELD_RESPONSIBILITY.md) 第 8 节与第 10 节。请由业务 Owner 直接在「Owner 决定 / 脱敏证据」列填写：

| 编号 | 待确认项 | 当前离线默认行为（已由测试锁定） | Owner 决定 / 脱敏证据 |
|---|---|---|---|
| **A1** | CordysCRM 真实分页行为与上限 | `list_all_customers` 要求 `total` 在翻页期间不变，单页默认 `20`，最大 `500` 页 | 真实单页上限：`UNKNOWN`；翻页期间 `total` 波动处理：`UNKNOWN` |
| **A2** | 发现 3：带时分秒的日期时间格式 | `followup_v0.py:_date` 仅接受 `YYYY-MM-DD`，含时间字符串全部转人工（`FU#24–25`） | 生产实际格式（`YYYY-MM-DD` / ISO-8601 / 时区）：`UNKNOWN` |
| **A3** | 发现 4：HTTP 暂不可用错误分类 | `503`/`429`/`401` 统一抛 `ContractDriftError`（`CRM#13`、`CRM#42`） | 是否拆分为可重试传输错误 vs 契约漂移：`UNKNOWN` |
| **A4** | 发现 5：纯空白 `customer_name` 处理 | 纯空白名称原样保留，不显示 `[未提供名称]`（`FU#26`、`BR#28`） | 是否统一 `.strip()` 判空：`UNKNOWN` |
| **A5** | 发现 6：客户详情接口（`/account/get/{id}`） | 维保流程仅用列表，未调用详情接口 | 是否需要拉取维保合同/负责人等详情字段：`UNKNOWN` |
| **A6** | 真实 CRM↔OTOBO 客户对应表（`crosswalk`） | 仅接受显式 `crosswalk.json`，无对应关系转人工 | 权威来源系统、字段键名与维护人角色：`UNKNOWN` |
| **A7** | 14 天陈旧度阈值与 `P1/P2/P3` 规则 | 超过 `14` 天未更新转人工（`FU#21–22`）；高优或逾期标 `P1` | 是否沿用 `14` 天及 `P1/P2/P3` 业务口径：`UNKNOWN` |
| **A8** | `evidence/crm_openapi_20261028.json` 归档位置 | 源 OpenAPI 文件未随精选导入入仓 | 受控归档路径与版本校验和：`UNKNOWN` |
| **A9** | 真实数据路径与报告 `provenance` 规范 | 桥接层拒绝非合成来源（`NonSyntheticSourceError`） | 生产报告允许展示的脱敏 `provenance` 格式：`UNKNOWN` |

---

## 清单 B｜P07 OTOBO `GenericInterface` 脱敏契约与 SLA 采集单

对应 [P07 BACKLOG](../../P07-after-sales-otobo/BACKLOG.md) 第 2、3 项与 [C_TICKET_001_CANDIDATE.md](../../P07-after-sales-otobo/docs/C_TICKET_001_CANDIDATE.md) 第 3、4 节。

### B1. GenericInterface 脱敏接口定义（可复制填写 JSON）

```json
{
  "otobo_version": "UNKNOWN",
  "webservice_name": "UNKNOWN",
  "auth_scheme_and_header_or_param_names": ["UNKNOWN"],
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

### B2. 正式售后 SLA 与边界收敛拍板表

| 编号 | 待确认项 | Owner 决定 / 脱敏证据 |
|---|---|---|
| **B2-1** | 正式售后 SLA（各优先级首次响应时限、解决时限） | `UNKNOWN` |
| **B2-2** | SLA 暂停计时条件（如等待客户反馈、节假日日历）与升级策略 | `UNKNOWN` |
| **B2-3** | P07/P05 边界差异收敛（[C_TICKET_001_CANDIDATE.md](../../P07-after-sales-otobo/docs/C_TICKET_001_CANDIDATE.md) 第 3 节第 2–5 项：`TicketID` 键名、可选字段校验、错误信封、`get_request` 路径与 URL 编码、`ManualReview` 用法） | `UNKNOWN` |

---

## 清单 C｜P08 能碳讲座/直播存量索引与工具评估采集单

对应 [P08 BACKLOG](../../P08-company-content-operations/BACKLOG.md) 第 2、3 项与 [CONTENT_ASSET_REGISTRY_TEMPLATE.md](../../P08-company-content-operations/docs/CONTENT_ASSET_REGISTRY_TEMPLATE.md) 第 4 节：

| 编号 | 待确认项 | 内容权利人 / Owner 填写 |
|---|---|---|
| **C1** | 存量讲座/直播批准内容索引（受控目录路径或清单编号，不含未授权原件） | `UNKNOWN` |
| **C2** | 真实内容运营 Owner 角色、内容权利审核人、技术把关人 | `UNKNOWN` |
| **C3** | 正式直播/发布渠道清单与对外发布审批流程 | `UNKNOWN` |
| **C4** | 归入公司业务线 `D5 知识运营域`（Wiki.js / 受控档案库）的目标归档路径 | `UNKNOWN` |
| **C5** | 自有内容辅助工具源码位置、版本、许可及与 P01 AI PPT 的边界 | `UNKNOWN` |

---

## 清单 D｜P05 基础设施部署来源链、Company Hermes 与 Wiki.js 准入单

对应 [P05 BACKLOG](../../P05-company-business-os/BACKLOG.md) 第 3、4 项与 [TARGET_ARCHITECTURE.md](TARGET_ARCHITECTURE.md) 第 3、4 节：

### D1. 受控部署来源链（非秘密 `SOURCE → BUILD → IMAGE → CONTAINER`）

| 系统组件 | 受权源码仓库与 Commit (`SOURCE`) | 构建方式 (`BUILD`) | 镜像标识/Digest (`IMAGE`) | 运行容器与角色 (`CONTAINER`) | 负责人角色 |
|---|---|---|---|---|---|
| CordysCRM | `UNKNOWN` | `UNKNOWN` | `UNKNOWN` | `UNKNOWN` | `UNKNOWN` |
| OTOBO（Web/Daemon/DB/Redis/ES） | `UNKNOWN` | `UNKNOWN` | `UNKNOWN` | `UNKNOWN` | `UNKNOWN` |
| Wiki.js（及自有扩展） | `UNKNOWN` | `UNKNOWN` | `UNKNOWN` | `UNKNOWN` | `UNKNOWN` |
| Company Hermes / Skills | `UNKNOWN` | `UNKNOWN` | `UNKNOWN` | `UNKNOWN` | `UNKNOWN` |

### D2. `D2/D3` 业务域真实源系统归属

| 业务域 | 候选契约 | 真实承载系统（CordysCRM / OTOBO / Wiki.js / 档案库） | 脱敏字段来源 |
|---|---|---|---|
| `D2 商务签约域` | [`C-HANDOVER-001`](D2_D3_CONTRACT_CANDIDATES.md) | `UNKNOWN` | `UNKNOWN` |
| `D3 项目交付域` | [`C-DELIVERY-001`](D2_D3_CONTRACT_CANDIDATES.md) | `UNKNOWN` | `UNKNOWN` |

---

## 生产切换总门禁（Go / No-Go）

在以下 5 项门禁全部变为 `PASS` 前，本仓代码保持 [`OfflineTransport`](../modules/cordyscrm-integration/adapters/transport.py) 默认离线，**禁止执行生产切换**：

1. [ ] **独立复核完成**：另一 Agent 完成对 `TARGET_ARCHITECTURE.md`、`C_TICKET_001_CANDIDATE.md`、`CONTENT_ASSET_REGISTRY_TEMPLATE.md`、`D2_D3_CONTRACT_CANDIDATES.md`、离线 `C-TICKET-001` 桥接（`BR#22–27`）及新增回归测试的独立复核。
2. [ ] **CordysCRM 与维保口径核实**：清单 A（`A1–A9`）由业务 Owner 确认，且真实数据路径另立任务经受控沙箱验证。
3. [ ] **OTOBO 契约与 SLA 核实**：清单 B（`B1`、`B2`）经脱敏证据确认，`C-TICKET-001` 从 `v0.1-candidate` 升级为已核验映射，并补齐基于真实字段名的只读测试。
4. [ ] **跨系统 `crosswalk` 权责明确**：显式客户对应表的维护源、更新机制与冲突人工复核责任人落地。
5. [ ] **部署来源链可追溯**：清单 D1 的 `SOURCE → BUILD → IMAGE → CONTAINER` 非秘密对应关系核验完毕，且通过脱敏与 `Company`/`Person` 域隔离检查。
