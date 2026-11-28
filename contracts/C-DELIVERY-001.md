# C-DELIVERY-001｜项目交付与验收转维保候选契约（Project Agent ↔ Technical Agent）

- 契约编号：`C-DELIVERY-001`
- 版本：`v0.1-candidate`（纯离线候选契约草案，非生产已核验协议）
- 域边界：仅限 `COMPANY` 业务域（`D3 项目交付域` + `D4 技术服务域` → `D1` 售后维保准入，对应 [7 步闭环](../docs/ARCHITECTURE.md) 第 3–5 步）
- 提供方：`Project Agent` 协同 `Technical Agent`（`P05` / `P07`）
- 消费方：第 6 步售后维保跟进流程（`P05 maintenance_service.py`，与 [`C-TICKET-001`](C-TICKET-001.md) 配合）
- 生产核验状态：`PENDING`（真实交付系统、OTOBO 施工/售后队列区分规则与生产字段 `UNKNOWN`，采集入口见 [docs/PRODUCTION_READINESS.md](../docs/PRODUCTION_READINESS.md) 清单 B1、D2）

---

## 1. 职责与核心护栏

1. **施工与售后工单显式隔离**：施工阶段工单必须通过显式队列或类型规则与售后维保工单隔离，禁止将未验收施工任务直接计入售后维保逾期。
2. **验收与维保有效期 Fail-Closed**：当 `delivery_stage != "accepted"`、缺少 `acceptance_ref`、或维保起止日期（`maintenance_start_on` / `maintenance_end_on`）缺失/无效时，禁止自动判定“维保有效”，保持 `maintenance_service.py` 的“维保合同有效性未提供”人工核实提示。
3. **跨合同客户一致性**：`crm_customer_id` 必须与关联 [`C-HANDOVER-001`](C-HANDOVER-001.md) 的客户标识一致，冲突时整单拒收。

---

## 2. 逻辑字段定义（候选）

| 逻辑字段 | 必填性（离线候选） | 取值与格式约束 | 缺失/异常行为（Fail-Closed） | 生产字段状态 |
|---|---|---|---|---|
| `_fixture_marker` | 离线必填 | 离线合成阶段固定等于 `COMPANY_OS_SYNTHETIC_ONLY_V0` | 未标记载荷拒收 | 仅限离线 |
| `project_id` | 必填 | 非空字符串，唯一标识交付项目 | 缺失、空白或重复时拒收 | `UNKNOWN` |
| `handover_id` | 必填 | 显式关联 `C-HANDOVER-001.handover_id` | 缺失或无法关联已签署交接单时转人工核实 | `UNKNOWN` |
| `crm_customer_id` | 必填 | 显式关联 `CordysCRMAdapter` 客户 `id` | 与 `handover_id` 客户不一致时拒收 | `UNKNOWN` |
| `delivery_stage` | 必填 | 候选词表：`planned` / `in_construction` / `pending_acceptance` / `accepted` / `on_hold` | 未知枚举值转人工核实，不推断为已验收 | `UNKNOWN` |
| `construction_ticket_refs` | 可选 | `list[str]`，关联施工工单号（与售后工单隔离） | 非字符串列表拒收；缺失不代表无施工任务 | `UNKNOWN` |
| `acceptance_ref` | 条件必填 | `delivery_stage == "accepted"` 时必填，指向受控验收单脱敏编号 | 标记已验收但缺失验收单引用时转人工核实 | `UNKNOWN` |
| `accepted_on` | 可选 | `YYYY-MM-DD` 日期字符串 | 格式无效或晚于基准日时转人工核实 | `UNKNOWN` |
| `maintenance_start_on` / `maintenance_end_on` | 可选 | `YYYY-MM-DD` 日期字符串，标识维保期起止 | 任一缺失、格式无效或 `end < start` 时保持“维保合同有效性待人工核实” | `UNKNOWN` |
| `archive_handoff_ref` | 可选 | 指向第 7 步 `D5 知识运营域`（Wiki.js / 档案库）的归档索引 | 缺失时提示“待归档总结”，不阻塞售后核实 | `UNKNOWN` |

---

## 3. 全合成示例（`COMPANY_OS_SYNTHETIC_ONLY_V0`）

```json
{
  "_fixture_marker": "COMPANY_OS_SYNTHETIC_ONLY_V0",
  "_contract_id": "C-DELIVERY-001",
  "_contract_version": "v0.1-candidate",
  "real_backend_schema": "UNVERIFIED",
  "project_id": "PRJ-FAKE-2026-001",
  "handover_id": "HO-FAKE-2026-001",
  "crm_customer_id": "CRM-FAKE-01",
  "delivery_stage": "accepted",
  "construction_ticket_refs": ["OTO-BUILD-FAKE-01"],
  "acceptance_ref": "ACC-FAKE-2026-001",
  "accepted_on": "2026-10-25",
  "maintenance_start_on": "2026-10-26",
  "maintenance_end_on": "2027-10-25",
  "archive_handoff_ref": "UNKNOWN"
}
```
