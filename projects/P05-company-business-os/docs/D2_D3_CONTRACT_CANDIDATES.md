# P05｜D2 签约交接与 D3 项目交付候选离线契约草案（`C-HANDOVER-001` / `C-DELIVERY-001`）

- 适用项目：P05（协同 P07、P08）
- 契约版本：`v0.1-candidate`（纯离线合成草案，**非生产接口协议**）
- 域边界：仅限 `COMPANY` 域（`D1 客户经营域` → `D2 商务签约域` → `D3 项目交付域` → `D4 技术服务域`）；**严格排除个人成长线（Person 域）及自然人/亲属身份信息**
- 输入版本：company-os `f5e2e31`
- 性质：**纯离线候选契约草案**。所有示例字段均带合成标记 `COMPANY_OS_SYNTHETIC_ONLY_V0`，真实 CordysCRM、OTOBO、合同/项目档案库字段名与状态枚举全部保持 `UNKNOWN` / `UNVERIFIED`
- 状态：待独立复核与业务 Owner 审核

---

## 1. 在公司 7 步主流程中的定位

本草案承接 [TARGET_ARCHITECTURE.md](TARGET_ARCHITECTURE.md) 第 5 节的 7 步闭环，补齐目前仓内空白的第 2 步（签约交接）、第 3 步（项目运营）与第 5 步（验收交付 → 转入第 6 步售后维保）的数据边界：

```text
[1. 商机跟进] ──(C-HANDOVER-001)──> [2. 签约交接] ──> [3. 项目运营] ──> [4. 施工执行]
  D1 CordysCRM    Sales -> Project     D1/D2 -> D3      D3 项目计划       D4 OTOBO
                                                                              │
[7. 归档总结] <──(P08 / Wiki.js)─── [6. 售后维护] <──(C-DELIVERY-001)── [5. 验收交付]
  D5 知识运营                         D1+D4 C-TICKET-001  转入维保期准入    D3/D4 -> D1
```

---

## 2. 候选契约 `C-HANDOVER-001`：签约交接（`Sales Agent` → `Project Agent`）

### 2.1 职责与边界

- **提供方**：`Sales Agent`（`D1 客户经营域` + `D2 商务签约域`）
- **消费方**：`Project Agent`（`D3 项目交付域` + `D1` 存续期客户服务）
- **核心护栏**：禁止在缺少显式客户 ID、合同标识或已签署确认状态时自动创建交付项目；严禁按客户名称模糊匹配客户档案。

### 2.2 逻辑字段清单（候选）

| 逻辑字段 | 必填性（离线候选） | 取值与格式约束（离线候选） | 缺失/异常行为（Fail-Closed） | 生产字段名与语义 |
|---|---|---|---|---|
| `_fixture_marker` | 必填 | 离线阶段必须等于 `COMPANY_OS_SYNTHETIC_ONLY_V0` | 拒收（不允许未标记输入进入离线流转） | 只限离线 |
| `handover_id` | 必填 | 非空字符串，唯一标识单次签约交接单 | 缺失、空白或重复时整单拒收 | **UNKNOWN** |
| `crm_customer_id` | 必填 | 非空字符串，须匹配 P05 `CordysCRMAdapter` 已核验客户 `id` 命名空间 | 缺失或不在客户清单内时转人工确认，禁止按名称猜测 | **UNKNOWN**（与 `account.id` 关系待确认） |
| `contract_ref` | 必填 | 非空字符串，指向受控合同系统的脱敏编号（不含合同全文或商业秘密） | 缺失或空白时禁止立项，转人工核实 | **UNKNOWN** |
| `contract_status` | 必填 | 离线候选词表：`signed` / `pending_approval` / `void` / `unknown` | 非 `signed` 一律禁止自动触发项目立项，转人工核实 | **UNKNOWN**（真实审批状态枚举未核验） |
| `signed_on` | 可选 | `YYYY-MM-DD` 日期字符串（缺失保持 `None`，不自动补当前日期） | 格式无效或晚于基准日时转人工核实 | **UNKNOWN**（是否含时分秒待确认） |
| `from_role` / `to_role` | 必填 | 脱敏角色标识，固定为 `Sales Agent` → `Project Agent`（不得填自然人姓名） | 角色不匹配时拒收 | 角色映射规则待确认 |
| `scope_summary_ref` | 可选 | 指向受控档案系统中的报价/范围摘要索引（不将商业报价原文写入代码仓） | 缺失时标记“交付范围待人工确认” | **UNKNOWN** |
| `maintenance_clause_present` | 可选 | 布尔值或 `None`（缺失不得默认为 `True` 或 `False`） | 缺失时延续 `followup_v0.py` 的“维保合同有效性未提供”人工核实提示 | **UNKNOWN** |

### 2.3 全合成交接样例（`COMPANY_OS_SYNTHETIC_ONLY_V0`）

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

---

## 3. 候选契约 `C-DELIVERY-001`：项目交付与验收转维保（`Project Agent` ↔ `Technical Agent`）

### 3.1 职责与边界

- **提供方**：`Project Agent`（`D3 项目交付域`）协同 `Technical Agent`（`D4` 施工执行）
- **消费方**：`D1/D4` 售后维保跟进流程（与 `C-TICKET-001` 共同向 P05 维保引擎提供合同/维保期准入依据）
- **核心护栏**：
  1. 施工工单与售后维保工单必须通过显式队列/工单类型区分（具体 OTOBO 字段待 P07 管理员确认），禁止把未验收施工工单直接当成售后维保逾期。
  2. 验收单缺失、状态非 `accepted` 或维保期止日缺失/格式无效时，禁止自动判定“维保有效”，统一转入 `待人工核实`（对应 [followup_v0.py](../modules/cordyscrm-integration/compatibility/company_maintenance_followup_v0/followup_v0.py) 当前的“维保合同有效性未提供”人工确认机制）。

### 3.2 逻辑字段清单（候选）

| 逻辑字段 | 必填性（离线候选） | 取值与格式约束（离线候选） | 缺失/异常行为（Fail-Closed） | 生产字段名与语义 |
|---|---|---|---|---|
| `_fixture_marker` | 必填 | 离线阶段必须等于 `COMPANY_OS_SYNTHETIC_ONLY_V0` | 拒收 | 只限离线 |
| `project_id` | 必填 | 非空字符串，唯一标识交付项目 | 缺失、空白或重复时拒收 | **UNKNOWN** |
| `handover_id` | 必填 | 显式关联 `C-HANDOVER-001.handover_id` | 缺失或无法关联已签署交接单时转人工核实 | **UNKNOWN** |
| `crm_customer_id` | 必填 | 显式关联 `CordysCRMAdapter` 客户 `id` | 与 `handover_id` 客户冲突时整批拒收，禁止跨客户合并 | **UNKNOWN** |
| `delivery_stage` | 必填 | 离线候选词表：`planned` / `in_construction` / `pending_acceptance` / `accepted` / `on_hold` | 未知取值转人工核实，不得推断为已验收 | **UNKNOWN** |
| `construction_ticket_refs` | 可选 | `list[str]`，关联的施工阶段工单号（须与售后维保工单区分） | 非字符串列表时拒收；缺失不代表无施工任务 | **UNKNOWN**（OTOBO 队列区分待确认） |
| `acceptance_ref` | 条件必填 | `delivery_stage == "accepted"` 时必填，指向受控验收单脱敏编号 | 已标验收但缺少验收单引用时转人工核实 | **UNKNOWN** |
| `accepted_on` | 可选 | `YYYY-MM-DD` 日期字符串 | 格式无效或晚于基准日时转人工核实 | **UNKNOWN** |
| `maintenance_start_on` / `maintenance_end_on` | 可选 | `YYYY-MM-DD` 日期字符串，标明维保服务有效期起止 | 任一缺失、格式无效或 `end < start` 时保持“维保合同有效性待人工核实” | **UNKNOWN** |
| `archive_handoff_ref` | 可选 | 指向第 7 步 `D5 知识运营域`（Wiki.js / 档案索引）的复盘归档位置 | 缺失时提示“待归档总结”，不影响售后核实 | **UNKNOWN** |

### 3.3 全合成交付与验收样例（`COMPANY_OS_SYNTHETIC_ONLY_V0`）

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

---

## 4. 非目标与生产准入前提

1. 本文件仅定义离线逻辑边界，**当前不实现任何真实 CRM/OTOBO/合同系统写入接口**，也不改变 `followup_v0.py` 与 `compat.py` 的现有离线规则。
2. 在将 `C-HANDOVER-001` / `C-DELIVERY-001` 编码为适配器或接入维保引擎前，须通过 [PRODUCTION_UNBLOCKING_CHECKLIST.md](PRODUCTION_UNBLOCKING_CHECKLIST.md) 取得业务 owner 对真实合同系统、项目交付字段、OTOBO 施工/售后队列区分及维保有效期口径的正式确认。
