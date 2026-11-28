# C-TICKET-001｜售后工单只读契约（P07 → P05）

- 契约编号：`C-TICKET-001`
- 版本：`v0.1-candidate`（离线候选只读契约，非生产已核验协议）
- 域边界：仅限 `COMPANY` 业务域（`D4 技术服务域` → `D1 客户经营域`，对应 7 步闭环第 6 步「售后维护」）
- 提供方：`P07`（[`otobo_adapter.py`](../projects/P07-after-sales-otobo/modules/otobo-adapter/otobo_adapter.py)）
- 消费方：`P05`（标准主干 [`maintenance_service.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/maintenance_service.py)；历史对照桥接 [`compat_bridge.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/adapters/compat_bridge.py)）
- 生产核验状态：`PARTIAL`（离线接口护栏与合成转换 `PASS`；真实 OTOBO `GenericInterface` 字段字典与正式 SLA 为 `UNVERIFIED` / `UNKNOWN`）

---

## 1. 标准领域对象定义（`Ticket`）

提供方规范化输出不可变 `Ticket` 对象，消费方（`P05 maintenance_service.py`）直接读取下列 6 个标准属性（不再经由 `demo_*` 字典二次中转），且与 [`adapters/mapping.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/adapters/mapping.py) 的 `OTOBO_FIELD_STATUS` 键名完全一致：

| 标准属性名 | 类型 | 必填与归一化规则 | 消费侧缺失/未知行为（Fail-Closed） | 生产源字段状态 |
|---|---|---|---|---|
| `ticket_id` | `str` | 必填非空字符串，去首尾空白；缺失或纯空白整批拒收 | 拒收（`ContractUnavailableError` / `MaintenanceContractError`） | `UNVERIFIED`（`UNKNOWN`） |
| `customer_ref` | `str \| None` | 可选字符串；未关联时为 `None`；跨系统仅经显式 `Crosswalk` 映射 CRM 客户 ID | 无显式 `Crosswalk` 映射时转 `ManualReview` / `unmatched`，严禁按客户名称猜测 | `UNVERIFIED`（`UNKNOWN`） |
| `state` | `str \| None` | 可选字符串；消费侧经显式词表映射至 `open` / `pending` / `closed` | 未提供或未映射记 `state_unknown` 告警，客户转 `待人工核实` | `UNVERIFIED`（`UNKNOWN`） |
| `priority` | `str \| None` | 可选字符串；消费侧经显式词表映射至 `high` / `normal` / `low` | 未提供或未映射记 `priority_unknown` 告警，不假设紧急，转 `待人工核实` | `UNVERIFIED`（`UNKNOWN`） |
| `followup_on` | `str \| None` | 可选日期字符串；默认要求 `YYYY-MM-DD`，可显式开启受控 ISO-8601 时间戳归一化 | 缺失记 `followup_date_missing`（不推断逾期）；格式无效或关闭工单残留日期转 `待人工核实` | `UNVERIFIED`（`UNKNOWN`） |
| `updated_at` | `str \| None` | 可选日期字符串；默认要求 `YYYY-MM-DD`，可显式开启受控 ISO-8601 时间戳归一化 | 缺失/格式无效、晚于基准日或超过 14 天未更新均转 `待人工核实` | `UNVERIFIED`（`UNKNOWN`） |

---

## 2. 提供方接口与拒绝条件（`P07 OTOBOAdapter`）

### 2.1 搜索请求描述：`search_request(contract, params=None)`
- **准入要求**：`contract` 必须为 `dict`，`status` 属于 `("PARTIAL", "VERIFIED")`，`search_path` 必须是以单斜杠 `"/"` 开头（且非协议相对路径 `"//"`）的字符串。
- **输出**：`{"method": "GET", "path": <search_path>, "params": dict(params or {})}`。
- **验证测试**：`OTOBO#14`、`OTOBO#15`、`OTOBO#22`、`OTOBO#34`。

### 2.2 详情请求描述：`get_request(contract, ticket_id)`
- **准入要求**：
  1. `contract` 必须为 `dict`，`status` 属于 `("PARTIAL", "VERIFIED")`。
  2. `get_path` 必须是以单斜杠 `"/"` 开头（非 `"//"`）且包含 `"{ticket_id}"` 占位符的字符串。
  3. `ticket_id` 必须为非空白且非点段（`"."` / `".."`）的字符串，替换前执行 `.strip()` 与 `urllib.parse.quote(..., safe="")` URL 百分号编码。
- **输出**：`{"method": "GET", "path": <编码替换后的路径>, "params": {}}`。
- **验证测试**：`OTOBO#16`、`OTOBO#17`、`OTOBO#23`、`OTOBO#24`、`OTOBO#31`、`OTOBO#34`。

### 2.3 搜索与详情响应规范化：`normalize_search_response` / `normalize_get_response`
- **离线标记与错误信封门禁**：仅接受携带 `"_fixture_marker": "COMPANY_OS_SYNTHETIC_ONLY_V0"` 且不含 `"error"` 或 `"status" in ("error", "ERROR", "failed")` 的合成载荷（搜索含 `"demo_ticket_records"` 列表，详情含 `"demo_ticket_record"` 对象）；未标记或错误信封一律抛 `ContractUnavailableError`（`OTOBO#18`、`OTOBO#19`、`OTOBO#25`–`OTOBO#28`、`OTOBO#33`）。
- **受控时间戳开关**：默认 `normalize_iso_timestamps=False` 原样保留字符串；显式开启为 `True` 时将合法 ISO-8601 时间戳（支持 1–9 位小数秒）归一为 `YYYY-MM-DD`，指定 `timestamp_tz` 时仅转换带偏移时间戳（`OTOBO#32`、`OTOBO#33`）。

### 2.4 显式客户关联：`link_customer(ticket, crosswalk)`
- 仅在 `ticket.customer_ref` 为非空字符串且显式命中非空白 `crosswalk` 目标值时返回 CRM 客户 ID，否则安全返回 `ManualReview`（`OTOBO#20`、`OTOBO#21`、`OTOBO#29`、`OTOBO#34`）。

---

## 3. 消费方双轨接入与已收敛边界

1. **标准领域编排直连（已收敛）**：P05 [`maintenance_service.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/maintenance_service.py) 直接消费 `CustomerPage + Sequence[Ticket] + Crosswalk`，消除历史 `demo_*` 二次转译与 `__UNMAPPED_SYNTHETIC_OTOBOKEY__/` 内部前缀（`MS#01`–`MS#03`）。
2. **`mapping.py` 字段名统一（已收敛）**：`OTOBO_FIELD_STATUS` 已由历史 `"TicketID"` 统一为 `"ticket_id"`，与 `Ticket` 属性一对一对齐（`CRM#45`）。
3. **跨客户同工单冲突保护**：同一 `ticket_id` 指向不同 `customer_ref` 时，消费侧立即抛 `MaintenanceContractError` 拒绝跨客户合并（`MS#08`）。
4. **启用 `READONLY_VERIFIED` 的前置条件**：须按 [docs/PRODUCTION_READINESS.md](../docs/PRODUCTION_READINESS.md) 清单 B 完成真实 `GenericInterface` 字段字典与正式 SLA 核验，使 `OTOBO_FIELD_STATUS` 六项及 `crosswalk.customer_link` 全部通过 `require_verified_for_readonly`（`MS#06`、`MS#07`）。
