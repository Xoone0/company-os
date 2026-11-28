# C-HANDOVER-001｜签约交接候选契约（Sales Agent → Project Agent）

- 契约编号：`C-HANDOVER-001`
- 版本：`v0.1-candidate`（纯离线候选契约草案，非生产已核验协议）
- 域边界：仅限 `COMPANY` 业务域（`D1 客户经营域` + `D2 商务签约域` → `D3 项目交付域`，对应 [7 步闭环](../docs/ARCHITECTURE.md) 第 2 步「签约交接」）
- 提供方：`Sales Agent`（`P05`）
- 消费方：`Project Agent`（`P05`）
- 生产核验状态：`PENDING`（生产源系统与真实字段名 `UNKNOWN`，采集入口见 [docs/PRODUCTION_READINESS.md](../docs/PRODUCTION_READINESS.md) 清单 D2）

---

## 1. 职责与核心护栏

1. **禁止无签署依据自动立项**：缺少显式客户 ID、受控合同索引或 `contract_status != "signed"` 时，严禁自动触发交付立项，统一转人工核实。
2. **禁止按客户名称模糊关联**：`crm_customer_id` 必须显式匹配 `CordysCRMAdapter` 已核验客户 `id` 命名空间。
3. **角色与商业秘密脱敏**：角色字段仅使用标准职能标识 `Sales Agent` / `Project Agent`；仓内仅传递合同摘要引用（`contract_ref` / `scope_summary_ref`），不存放合同正文、报价金额明细或自然人信息。

---

## 2. 逻辑字段定义（候选）

| 逻辑字段 | 必填性（离线候选） | 取值与格式约束 | 缺失/异常行为（Fail-Closed） | 生产字段状态 |
|---|---|---|---|---|
| `_fixture_marker` | 离线必填 | 离线合成阶段固定等于 `COMPANY_OS_SYNTHETIC_ONLY_V0` | 未标记载荷拒收 | 仅限离线 |
| `handover_id` | 必填 | 非空字符串，唯一标识单次签约交接单 | 缺失、空白或重复时整单拒收 | `UNKNOWN` |
| `crm_customer_id` | 必填 | 非空字符串，匹配 P05 `CordysCRMAdapter` 客户 `id` | 缺失或未命中客户清单时转人工确认 | `UNKNOWN` |
| `contract_ref` | 必填 | 非空字符串，指向受控合同系统的脱敏编号 | 缺失或空白时禁止立项，转人工核实 | `UNKNOWN` |
| `contract_status` | 必填 | 候选词表：`signed` / `pending_approval` / `void` / `unknown` | 非 `signed` 一律禁止自动进入项目交付，转人工核实 | `UNKNOWN` |
| `signed_on` | 可选 | `YYYY-MM-DD`（或经受控开关归一化的标准 ISO 时间戳；缺失保持 `None`） | 格式无效或晚于基准日时转人工核实 | `UNKNOWN` |
| `from_role` / `to_role` | 必填 | 固定职能标识 `Sales Agent` → `Project Agent` | 角色不符或填入个人姓名时拒收 | 待确认 |
| `scope_summary_ref` | 可选 | 受控档案库中的交付范围摘要引用 | 缺失时标记“交付范围待人工确认” | `UNKNOWN` |
| `maintenance_clause_present` | 可选 | `bool \| None`（缺失保持 `None`，不得默认推断为有效） | 缺失时维持维保环节“维保合同有效性未提供”人工核实提示 | `UNKNOWN` |

---

## 3. 全合成示例（`COMPANY_OS_SYNTHETIC_ONLY_V0`）

```json
{
  "_fixture_marker": "COMPANY_OS_SYNTHETIC_ONLY_V0",
  "_contract_id": "C-HANDOVER-001",
  "_contract_version": "v0.1-candidate",
  "real_backend_schema": "UNVERIFIED",
  "handover_id": "HO-FAKE-2026-001",
  "crm_customer_id": "CRM-FAKE-01",
  "contract_ref": "CTR-FAKE-2026-001",
  "contract_status": "signed",
  "signed_on": "2026-10-20",
  "from_role": "Sales Agent",
  "to_role": "Project Agent",
  "scope_summary_ref": "synthetic://d2/contracts/CTR-FAKE-2026-001/scope_summary.md",
  "maintenance_clause_present": null
}
```
