# P07｜候选 C-TICKET-001 只读契约草案

- 任务：P07 BACKLOG 第 1、1a 项（同时作为 P05 BACKLOG 第 2 项的 P07 侧契约输入）
- 契约标识与版本：`C-TICKET-001`（`v0.1-candidate`，只读合成草案，非生产接口契约）
- 提供方：P07（`projects/P07-after-sales-otobo/modules/otobo-adapter/otobo_adapter.py`）
- 消费者：P05（`projects/P05-company-business-os/modules/cordyscrm-integration/compatibility/`）
- 输入版本：company-os `02e1bbb`
- 状态：待复核。本草案由 Antigravity 编写，需另一 Agent 独立复核并由 P05/P07 双方审核。
- 依据：`otobo_adapter.py`、`tests/test_otobo_adapter.py`（原 8 项 + 失败路径补充 8 项，共 16 项测试）与合成夹具 `tests/fixtures/maintenance/otobo_ticket_search.json`。本草案不证明任何 OTOBO 生产配置、真实字段或 SLA。

## 断言编号约定

`OTOBO#14` 表示 `projects/P07-after-sales-otobo/modules/otobo-adapter/tests/test_otobo_adapter.py` 中名称以 `test_14_` 开头的测试（沿用 R1 拆分前的序号 `14` 至 `21`，新增失败路径测试编号为 `22` 至 `29`）。跨系统消费侧断言引用 P05 的 `CP#NN`（`test_compat.py`）和 `CRM#NN`（`test_crm_adapter.py`）。

---

## 1. 已由测试覆盖 / 仍需管理员证据对照表

| 契约维度 | 已由本地测试覆盖（合成行为与断言） | 仍需管理员 / 售后负责人证据（当前均为 `UNKNOWN` / `UNVERIFIED`） |
|---|---|---|
| **工单搜索请求描述**<br>（`search_request`） | 必须显式传入 `contract`；`status` 仅接受 `PARTIAL` 或 `VERIFIED`；`search_path` 必须是以 `/` 开头的字符串；拒绝非字典契约、默认路径与 `UNVERIFIED` 状态，返回 `{"method": "GET", "path": ..., "params": ...}`（`OTOBO#14`、`OTOBO#15`、`OTOBO#22`） | 生产 OTOBO `GenericInterface` Webservice 名称、真实搜索路径、HTTP 方法（`GET` 或 `POST`）、查询参数名与分页机制 **UNKNOWN** |
| **工单详情请求描述**<br>（`get_request`） | 必须显式传入 `contract`；`status` 仅接受 `PARTIAL` 或 `VERIFIED`；`get_path` 必须包含 `{ticket_id}` 占位符的字符串；`ticket_id` 必须非空白；拒绝无占位符路径并替换去空白的 `{ticket_id}`（`OTOBO#16`、`OTOBO#17`、`OTOBO#23`、`OTOBO#24`） | 生产单工单读取路径模板、路径参数或查询参数形式、`TicketID` 与 `TicketNumber` 的选用规则 **UNKNOWN** |
| **网络传输与认证** | 适配器不内置任何网络客户端、默认端点或凭据；仅生成纯字典请求描述（`OTOBO#15`、`OTOBO#17`） | 生产认证方式（Basic Auth / Token / Session）、请求头名称、网关与容器网络拓扑 **UNKNOWN** |
| **搜索响应信封校验**<br>（`normalize_search_response`） | 仅接受携带 `_fixture_marker == "COMPANY_OS_SYNTHETIC_ONLY_V0"` 且包含 `demo_ticket_records` 数组的字典；无标记、标记错误、缺失/非数组记录集、非对象元素一律抛 `ContractUnavailableError`（`OTOBO#18`、`OTOBO#19`、`OTOBO#25`、`OTOBO#26`、`OTOBO#27`） | 生产 `TicketSearch` / `TicketGet` 响应顶层结构、分页元数据、错误响应结构及 HTTP 状态码语义 **UNKNOWN** |
| **工单字段规范化**<br>（`Ticket` 数据类） | 从合成记录提取 `ticket_id`（必填，去首尾空白，缺失或空白抛错）及可选字段 `customer_ref`、`state`、`priority`、`followup_on`、`updated_at`，缺失保持 `None`（`OTOBO#18`、`OTOBO#28`） | 6 个核心字段在 OTOBO 中的真实字段名（含 DynamicField）、状态/优先级真实枚举值、日期时间格式与时区 **UNVERIFIED / UNKNOWN** |
| **跨系统客户关联与人工复核**<br>（`link_customer`） | 仅当 `ticket.customer_ref` 非空且在显式 `crosswalk` 字典中命中时返回 CRM 客户 ID；未命中、`customer_ref` 为空或 `crosswalk` 为空时返回 `ManualReview`（含 `reason`、`ticket_id`、`customer_ref`），绝不按名称猜测（`OTOBO#20`、`OTOBO#21`、`OTOBO#29`） | 生产 OTOBO `CustomerID` / `CustomerUserID` 与 CordysCRM 客户 ID 的权威映射来源、维护人及同步机制 **UNKNOWN** |
| **SLA 与维保跟进规则** | P07 不推断逾期或 SLA 等级；P05 侧字段守卫拒绝将 `OTOBO_FIELD_STATUS` 中的 `UNVERIFIED` 字段升级为已核验（`CRM#22`、`CP#06`–`CP#09`、`CP#22`） | 正式售后 SLA 状态机、各优先级响应/解决时限、暂停条件、升级链路与售后责任人 **UNKNOWN** |

---

## 2. 现有测试的只读契约映射

### 2.1 工单查询请求描述：`OTOBOAdapter.search_request(contract, params=None)`

- **调用输入**：
  - `contract: dict`：必须包含 `"status"`（取值为 `"PARTIAL"` 或 `"VERIFIED"`）与 `"search_path"`（以 `"/"` 开头的字符串）。
  - `params: dict | None`：可选查询参数字典，默认空字典 `{}`。
- **成功输出**：
  - `{"method": "GET", "path": <search_path>, "params": <浅拷贝字典>}`。
- **拒绝条件（均抛 `ContractUnavailableError`）**：
  1. `contract` 不是 `dict`（报错 `"explicit OTOBO contract is required"`，`OTOBO#22`）。
  2. `contract.get("status")` 不在 `("PARTIAL", "VERIFIED")` 内（报错 `"OTOOBO search contract status is not PARTIAL/VERIFIED"`，`OTOBO#14`）。
  3. `contract.get("search_path")` 不是 `str` 或不以 `"/"` 开头（报错 `"OTOOBO search_path is unavailable"`，`OTOBO#22`）。
- **覆盖测试**：`OTOBO#14`（无默认路径、拒绝 `UNVERIFIED`）、`OTOBO#15`（显式 `PARTIAL` 契约与 `params` 透传）、`OTOBO#22`（非字典 `contract`、缺失或非 `/` 开头 `search_path`、`VERIFIED` 状态与默认空 `params`）。
- **合成调用示例**（仅限离线测试，`/Ticket` 非真实生产路径）：
  ```json
  {
    "_example_scope": "COMPANY_OS_SYNTHETIC_ONLY_V0",
    "input_contract": {"status": "PARTIAL", "search_path": "/Ticket"},
    "input_params": {"limit": 5},
    "output_descriptor": {"method": "GET", "path": "/Ticket", "params": {"limit": 5}}
  }
  ```

### 2.2 工单详情请求描述：`OTOBOAdapter.get_request(contract, ticket_id)`

- **调用输入**：
  - `contract: dict`：必须包含 `"status"`（`"PARTIAL"` 或 `"VERIFIED"`）与 `"get_path"`（包含 `"{ticket_id}"` 占位符的字符串）。
  - `ticket_id: str`：非空白字符串。
- **成功输出**：
  - `{"method": "GET", "path": <替换 {ticket_id} 后的路径>, "params": {}}`。
- **拒绝条件（均抛 `ContractUnavailableError`）**：
  1. `contract` 不是 `dict`（报错 `"explicit OTOBO contract is required"`，`OTOBO#23`）。
  2. `contract.get("status")` 不在 `("PARTIAL", "VERIFIED")` 内（报错 `"OTOOBO get contract status is not PARTIAL/VERIFIED"`，`OTOBO#23`）。
  3. `contract.get("get_path")` 不是 `str` 或不包含 `"{ticket_id}"`（报错 `"OTOOBO get_path is unavailable/unknown"`，`OTOBO#16`、`OTOBO#23`）。
  4. `ticket_id` 不是 `str` 或 `ticket_id.strip()` 为空（报错 `"ticket_id must be non-empty"`，`OTOBO#24`）。
- **覆盖测试**：`OTOBO#16`（缺失 `get_path` 或不含占位符时拒绝）、`OTOBO#17`（显式占位符替换为 `/Ticket/T-1`）、`OTOBO#23`（非字典 `contract`、非 `PARTIAL`/`VERIFIED` 状态、非字符串 `get_path`）、`OTOBO#24`（空/空白/非字符串 `ticket_id` 拒绝与首尾空白剥离）。
- **合成调用示例**（仅限离线测试）：
  ```json
  {
    "_example_scope": "COMPANY_OS_SYNTHETIC_ONLY_V0",
    "input_contract": {"status": "PARTIAL", "get_path": "/Ticket/{ticket_id}"},
    "input_ticket_id": "T-1",
    "output_descriptor": {"method": "GET", "path": "/Ticket/T-1", "params": {}}
  }
  ```

### 2.3 查询响应规范化：`OTOBOAdapter.normalize_search_response(payload)`

- **调用输入**：
  - 带显式合成标记 `"_fixture_marker": "COMPANY_OS_SYNTHETIC_ONLY_V0"` 与 `"demo_ticket_records": [...]` 的字典（见 `tests/fixtures/maintenance/otobo_ticket_search.json`）。
- **成功输出**：`list[Ticket]`（不可变 dataclass 列表）。
- **字段映射与契约状态**：

| `Ticket` 属性 | 合成夹具源键（`otobo_ticket_search.json`） | P05 `mapping.json` 逻辑键 | 必填与归一化规则（`otobo_adapter.py`） | 生产字段名与语义 |
|---|---|---|---|---|
| `ticket_id` | `demo_ticket_key` | `ticket_id` | 必填非空字符串，执行 `.strip()`；缺失或空白整批抛 `ContractUnavailableError`（`OTOBO#18`、`OTOBO#28`） | **UNKNOWN**（`UNVERIFIED`） |
| `customer_ref` | `demo_otobo_customer_key` | `otobo_customer_ref` | 可选，原样读取 `row.get(...)`，缺失为 `None`（`OTOBO#18`） | **UNKNOWN**（`UNVERIFIED`） |
| `state` | `demo_ticket_state` | `state` | 可选，原样读取，不在 P07 侧映射本地枚举（`OTOBO#18`） | **UNKNOWN**（`UNVERIFIED`） |
| `priority` | `demo_ticket_priority` | `priority` | 可选，原样读取，不在 P07 侧映射本地枚举（`OTOBO#18`） | **UNKNOWN**（`UNVERIFIED`） |
| `followup_on` | `demo_followup_day` | `followup_on` | 可选，原样读取，缺失为 `None`，不推断逾期（`OTOBO#18`） | **UNKNOWN**（`UNVERIFIED`） |
| `updated_at` | `demo_record_update_day` | `updated_at` | 可选，原样读取，缺失为 `None`（`OTOBO#18`） | **UNKNOWN**（`UNVERIFIED`） |

- **拒绝条件（均抛 `ContractUnavailableError`）**：
  1. `payload` 不是 `dict` 或 `payload.get("_fixture_marker") != "COMPANY_OS_SYNTHETIC_ONLY_V0"`（报错 `"real OTOBO response schema is unavailable; only marked synthetic fixtures are accepted"`，`OTOBO#19`、`OTOBO#25`）。
  2. `payload.get("demo_ticket_records")` 不是 `list`（报错 `"synthetic OTOBO fixture requires demo_ticket_records"`，`OTOBO#26`）。
  3. 任一元素 `row` 不是 `dict`（报错 `"ticket row {idx} must be an object"`，`OTOBO#27`）。
  4. 任一元素缺失 `demo_ticket_key`、非 `str` 或空白（报错 `"ticket row {idx} requires demo_ticket_key"`，`OTOBO#28`）。
- **覆盖测试**：`OTOBO#18`、`OTOBO#19`、`OTOBO#25`、`OTOBO#26`、`OTOBO#27`、`OTOBO#28`。

### 2.4 客户关联与人工复核闭环：`OTOBOAdapter.link_customer(ticket, crosswalk)`

- **调用输入**：
  - `ticket: Ticket`：已规范化的工单对象。
  - `crosswalk: dict[str, str] | None`：`{otobo_customer_ref: crm_customer_id}` 显式映射字典。
- **输出与分流规则**：
  - **显式命中**：当 `ticket.customer_ref` 非空、`crosswalk` 非空且 `ticket.customer_ref in crosswalk` 时，返回对应的 `crm_customer_id: str`（`OTOBO#21`）。
  - **未命中转人工**：其他所有情况（`customer_ref` 为 `None`/空串、`crosswalk` 为 `None`/空字典、或 `customer_ref` 不在 `crosswalk` 中），返回 `ManualReview(reason="OTOBO customer_ref has no explicit crosswalk to CRM customer ID", ticket_id=ticket.ticket_id, customer_ref=ticket.customer_ref)`（`OTOBO#20`、`OTOBO#29`）。
- **合成输出示例**：
  ```json
  {
    "_example_scope": "COMPANY_OS_SYNTHETIC_ONLY_V0",
    "linked_case": {
      "ticket_id": "OTO-FAKE-101",
      "customer_ref": "OBO-FAKE-A",
      "result": "CRM-FAKE-01"
    },
    "manual_review_case": {
      "ticket_id": "OTO-FAKE-ORPHAN",
      "customer_ref": "OBO-FAKE-MISSING",
      "result": {
        "type": "ManualReview",
        "reason": "OTOBO customer_ref has no explicit crosswalk to CRM customer ID",
        "ticket_id": "OTO-FAKE-ORPHAN",
        "customer_ref": "OBO-FAKE-MISSING"
      }
    }
  }
  ```

---

## 3. 与 P05 消费者对齐的边界核查与发现

在对照 P07 `otobo_adapter.py` 与 P05 `compat.py` / `mapping.py` 时，记录以下边界现状与差异（不修改 `otobo_adapter.py` 产品代码，供 P05 BACKLOG 第 2 项双方审核）：

1. **P05 桥接现状说明（已在 `company-os#10` 补充 `Ticket` 离线桥接）。**
   - `company-os#7` 初稿核查时，P05 的 `compat_bridge.py` 仅桥接了 `CordysCRMAdapter` 的 `CustomerPage`。随后 P05 在 `company-os#10`（对应 P05 BACKLOG 第 2 项）新增了 `otobo_tickets_to_compat_payload` 与 `BR#22–27` 测试，支持 `build_report_from_adapter` / `build_report_from_crm` 直接消费 P07 规范化 `Ticket` 序列，不修改 `compat.py` 与 `followup_v0.py`。
   - P07 的 `link_customer` 返回 `ManualReview` 数据类；P05 的 `compat.py:_read_otobo` 则将未映射客户改写为保留前缀 `"__UNMAPPED_SYNTHETIC_OTOBOKEY__/" + (raw_ref or "missing")`，再由 `followup_v0.py` 归入 `unmatched` 清单。两者在消费者层已通过 `Ticket` 桥接贯通，`ManualReview` 是否直接参与上游筛选仍待双方复核。
2. **字段名硬编码与 `mapping.py` 键名差异。**
   - `otobo_adapter.py` 硬编码读取 `demo_ticket_key` 等 6 个合成键；P05 `compat.py` 通过 `mapping.json` 的 `otobo_fields` 映射表读取。
   - P05 `adapters/mapping.py` 的 `OTOBO_FIELD_STATUS` 登记键名为 `"TicketID"`（首字母大写），而 `Ticket` 数据类与 `mapping.json` 使用 `"ticket_id"`。
3. **可选字段的非字符串校验与空串归一化不一致。**
   - `otobo_adapter.py` 对 `customer_ref`、`state`、`priority`、`followup_on`、`updated_at` 直接使用 `row.get(...)`，若传入整数（如 `123`）或空字符串 `""` 会原样放入 `Ticket`（由 `OTOBO#30` 特征锁定）。
   - P05 `compat.py:_optional_string` 会将 `""` 转为 `None`，且在字段值非 `str` 时抛 `OfflineContractError`（由 `CP#26` 与 `BR#27` 覆盖）。
4. **上游错误信封与同工单跨客户冲突仅在 P05 校验。**
   - P05 `compat.py` 拒绝含 `"error"` 或 `"status" in ("error", "ERROR", "failed")` 的信封（`CP#15`），并拒绝同一 `ticket_id` 指向不同 `otobo_customer_ref` 的记录（`CP#21`）；P07 `normalize_search_response` 未做这两项检查。
5. **`get_request` 的路径校验与编码细节。**
   - `get_request` 仅检查 `"{ticket_id}" in path`，未像 `search_request` 那样要求 `path.startswith("/")`；替换 `{ticket_id}` 时直接字符串替换，未像 P05 `CordysCRMAdapter.detail_request` 那样做 URL 百分号编码（`urllib.parse.quote`）（由 `OTOBO#31` 特征锁定）。
   - `otobo_adapter.py` 目前只有 `normalize_search_response`，没有 `normalize_get_response`。
6. **适配器失败路径断言补齐与变异核对（已补测 `OTOBO#22–29`）。**
   - 原 8 项测试（`OTOBO#14–21`）仅触发 `otobo_adapter.py` 中 11 处 `ContractUnavailableError` 的 3 处（例如 `OTOBO#14` 传入 `{}` 在 `status` 检查即提前报错，未到达 `search_path` 检查）。
   - 现已新增 `OTOBO#22` 至 `OTOBO#29` 共 8 项合成测试，覆盖全部 11 处 `ContractUnavailableError` 分支及 `link_customer` 的空 `customer_ref` / 空 `crosswalk` 分支；在临时副本中逐项破坏 14 处检查，目标测试均按预期失败。

---

## 4. 待管理员与业务 Owner 确认事项

1. **OTOBO `GenericInterface` 真实脱敏契约**：Webservice 名称、Search/Get 真实路径、HTTP 方法、请求体/查询参数结构及认证方式（对应 P07 BACKLOG 第 2 项）。
2. **真实工单字段字典与枚举映射**：`ticket_id`、`customer_ref`、`state`、`priority`、`followup_on`、`updated_at` 在生产 OTOBO 中的真实字段名、状态与优先级完整枚举表、日期/时间格式（是否包含时分秒与时区）。
3. **正式售后 SLA 规则**：各优先级的响应与解决时限、暂停计时条件、升级策略及售后负责人（对应 P07 BACKLOG 第 3 项）。
4. **P07 与 P05 桥接收敛决定**：基于 P05 已落地的 `otobo_tickets_to_compat_payload` 候选离线桥接（`company-os#10`），确认第 3 节第 2–5 项差异（`TicketID` 命名、`ManualReview` 用法、可选字段类型校验、URL 编码与错误信封检查）是否在升级为正式契约时一并收敛。
