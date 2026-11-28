# P05｜CRM→维保数据流字段责任表

- 任务：BACKLOG 第 1、1a、1b 项
- 输入版本：company-os `cdbe079`
- 状态：已独立复核（2026-11-17，Antigravity，输入 `02e1bbb`）。
- 依据：现有代码、测试和合成样例。本表不证明任何生产行为。
- 断言补充：2026-11-04 在输入 `f245687` 上为第 9 节的失败路径补了测试，只加测试，未改产品代码。
- 代码修复：2026-11-04 在输入 `0025c5f` 上按 owner 决定修复发现 1、2。
- 独立复核：2026-11-17 在输入 `02e1bbb` 上逐行核对第 1 至 7 节共 49 行、96 处断言引用（其中第 2 节 `list`、`list[].name`、响应 `current`/`pageSize`、详情 `name` 四行的断言覆盖正常/可选路径，非字符串/非整数/缺失分支由代码静态核实），复核第 8 节 6 项发现与第 9 节失败路径测试，并在临时副本中执行 30 处破坏性变异核对，目标测试均按预期失败。
- 架构升级：2026-11-27 在输入 `149ab84` 上保留 `compatibility/` 作为不可变黄金基准，新增标准领域编排层 `maintenance_service.py`（消除 `demo_*` 二次绕路）、双轨执行模式门禁（`SYNTHETIC_OFFLINE` / `READONLY_VERIFIED`），并收敛发现 3–5（受控 ISO 时间戳开关、HTTP `429/502/503` 暂态错误拆分、纯空白客户名判空）及 `mapping.py` 的 `ticket_id` 命名。详见顶层 [docs/ARCHITECTURE.md](../../../docs/ARCHITECTURE.md)。

## 数据流

```text
标准主干：CRM 响应 → crm_adapter(CustomerPage) ─┐
          OTOBO 响应 → P07 otobo_adapter(Ticket)┴→ maintenance_service（领域编排与双轨门禁）
黄金对照：crm_adapter + otobo_adapter → compat_bridge → compatibility/compat → followup_v0
```

## 怎么读

**分类**

|标记|含义|
|---|---|
|源 schema|代码记录为来自恢复的 CordysCRM OpenAPI，`adapters/mapping.py` 标为 `VERIFIED_SCHEMA`|
|离线推导|离线代码自己加的规则，schema 没有要求，或者无法从本仓确认|
|待 owner|字段或取值只有合成依据，真实含义需要 owner 确认|

**源 schema 的证据限制**　`adapters/crm_adapter.py` 写明契约来自 `evidence/crm_openapi_20261028.json`，这个文件不在本仓（`evidence/` 被 `.gitignore` 排除）。所以「源 schema」只表示代码里记录了这个结论，本次没有对照原始 schema。

**断言编号**　`CRM#01` 表示下列文件中名称以 `test_01_` 开头的测试。

|前缀|文件（相对 `modules/cordyscrm-integration/`）|
|---|---|
|CRM|`tests/test_crm_adapter.py`|
|BR|`tests/test_compat_bridge.py`|
|MS|`tests/test_maintenance_service.py`|
|HD|`tests/test_handover_delivery_service.py`|
|CP|`compatibility/company_maintenance_offline_compat_v0_1/tests/test_compat.py`|
|FU|`compatibility/company_maintenance_followup_v0/tests/test_followup_v0.py`|

「生产含义」一列写 UNKNOWN 的，都是本仓无法核验的内容。

## 1. CRM 请求（`crm_adapter.py`）

|字段|分类|责任与行为|失败行为|断言|生产含义|
|---|---|---|---|---|---|
|`POST /account/page`|源 schema|列表请求路径|—|CRM#01|UNKNOWN|
|`GET /account/get/{id}`|源 schema|详情请求路径，id 做 URL 编码|空 id 抛 `ContractDriftError`|CRM#02、CRM#03|UNKNOWN|
|`current`、`pageSize`|源 schema|写入请求体|小于 1 时抛 `ContractDriftError`|CRM#01、CRM#23、CRM#24|UNKNOWN|
|`keyword`|待 owner|有值时写入请求体。`mapping.py` 没有登记此字段|—|CRM#01|UNKNOWN|
|`CSRF-TOKEN`、`X-AUTH-TOKEN`|源 schema|只声明请求头名称，值为占位符，代码不含凭据|—|CRM#01、CRM#11|认证方式 UNKNOWN|
|网络访问|离线推导|默认 `OfflineTransport` 拒绝所有请求|抛 `OfflineNetworkDisabled`|CRM#12|不适用|
|全量读取|离线推导|`list_all_customers` 逐页请求，直到累计条数等于 `total`。页数上限默认 500|`total` 变化、跨页重复 id、读够前遇到空页、累计超过 `total`、超过页数上限都抛 `IncompleteCustomerListError`，不返回部分结果|CRM#25、CRM#28、CRM#29、CRM#31、CRM#32、CRM#34|真实分页行为和单页上限 UNKNOWN|

## 2. CRM 响应规范化（`crm_adapter.py`）

|字段|分类|责任与行为|失败行为|断言|生产含义|
|---|---|---|---|---|---|
|`list`|源 schema|必须是数组|缺失或类型错误时抛错|CRM#04|UNKNOWN|
|`items`（历史别名）|离线推导|不接受，出现即拒绝|抛 `ContractDriftError`|CRM#05、BR#10|UNKNOWN|
|`total`|离线推导|字段来自 schema；「必须是整数且不小于行数」是离线规则|抛 `ContractDriftError`|CRM#08|与分页的关系 UNKNOWN|
|`list[].id`|离线推导|schema 中列表项 `id` 非必填（`CRM_FIELD_REQUIREDNESS`），适配器要求必填|整页拒绝|CRM#06、BR#08|真实是否会缺失 UNKNOWN|
|`list[].id` 唯一性|离线推导|同一页不允许重复|整页拒绝|CRM#07、BR#09|UNKNOWN|
|`list[].name`|源 schema|可选，缺失或纯空白统一归一为 `None`，不补默认值|非字符串时抛错|CRM#09、CRM#44、BR#07、BR#28|UNKNOWN|
|响应 `current`、`pageSize`|源 schema|可选，透传到 `CustomerPage`|非整数时抛错|CRM#04|UNKNOWN|
|详情 `id`|源 schema|必填|抛 `ContractDriftError`|CRM#10|UNKNOWN|
|详情 `name`|源 schema|可选，缺失或纯空白统一归一为 `None`|非字符串时抛错|CRM#10、CRM#44|UNKNOWN|
|HTTP 状态|离线推导|只接受 200；`429/502/503` 拆分为暂态上游错误|`429/502/503` 抛 `TransientUpstreamError`，其余非 200 抛 `ContractDriftError`|CRM#13、CRM#42、CRM#43|错误码重试策略 UNKNOWN|

## 3. 桥接（`compat_bridge.py`）

|字段|分类|责任与行为|失败行为|断言|生产含义|
|---|---|---|---|---|---|
|`id`→`items[].id`、`name`→`items[].name`|离线推导|把规范化页面转成兼容层输入，缺失或纯空白 `name` 归一为 `None`|非 `CustomerPage` 或非字符串 `name` 抛 `TypeError`|BR#01、BR#07、BR#13、BR#28|UNKNOWN|
|`crm_fields`|离线推导|把合成映射的 CRM 字段换成 `id`、`name`，其余映射不变|未标记的映射抛 `ValueError`|BR#02、BR#14|UNKNOWN|
|`_fixture_marker`|离线推导|只给来源明确的页面加合成标记，见下方「来源标记」|其他来源抛 `NonSyntheticSourceError`|BR#01、BR#15、BR#16|只限离线，见发现 2|
|`total`|离线推导|必须等于条目数才能进入桥接，然后原样传递|不相等时抛 `IncompleteCustomerListError`|BR#01、BR#17|真实分页行为 UNKNOWN，见发现 1|
|`CustomerPage.source`|离线推导|记录页面来源，桥接层据此决定能否加合成标记，见下方「来源标记」|`unverified`、`readonly_transport` 或未知取值不能进入合成桥接|CRM#38–41、CRM#46、BR#15、BR#16、BR#28|桥接只限离线，`readonly_transport` 走 `maintenance_service.py`|
|`Ticket`（`C-TICKET-001` 候选）→`demo_ticket_records`|离线推导|`otobo_tickets_to_compat_payload` 按 `otobo_fields` 把 P07 规范化 `Ticket` 序列转成兼容层合成输入，可选字段 `None` 原样保留|非序列或非 `C-TICKET-001` 对象抛 `TypeError`；映射未标记或 `otobo_fields` 不完整抛 `ValueError`|BR#22、BR#23、BR#24、BR#25、BR#26、BR#27|只限离线，真实 OTOBO 契约见 [C-TICKET-001](../../../contracts/C-TICKET-001.md)|

### 来源标记

桥接层不再给任何输入都加合成标记，而是看 `CustomerPage.source`。

|`source`|何时设置|能否进入合成桥接（`compat_bridge`）|能否进入 `maintenance_service`|
|---|---|---|---|
|`synthetic_fixture`|`normalize_list_response` 看到响应里的 `_fixture_marker` 完全等于合成标记|能|仅 `SYNTHETIC_OFFLINE` 模式允许|
|`offline_transport`|`list_customers` 或 `list_all_customers` 经 `OfflineTransport`、`MockTransport` 读取|能|仅 `SYNTHETIC_OFFLINE` 模式允许|
|`readonly_transport`|经显式注入的 `ReadonlyTransport` 读取（且拒绝带 `_fixture_marker` 载荷）|不能，抛 `NonSyntheticSourceError`|仅在 `READONLY_VERIFIED` 且 `require_verified_for_readonly` 全部通过时允许|
|`unverified`|其他所有情况，包括默认值与 transport 子类|不能，抛 `NonSyntheticSourceError`|不能，双模式均拒绝|

规则：

- 经 transport 读取时，来源只由精确 transport 类型决定，响应体里的标记不能将未验证传输提升为受信任来源。
- transport 类型按精确类型判断。子类和自称离线/只读的 transport 都算 `unverified`。

限制：

- 这是防止误用的门禁约束。真实生产上线仍需按 [docs/PRODUCTION_READINESS.md](../../../docs/PRODUCTION_READINESS.md) 完成全部 5 道 Go/No-Go 核验后，方可解锁 `READONLY_VERIFIED`。

## 4. 兼容层 CRM 输入（`compat.py`）

|字段|分类|责任与行为|失败行为|断言|生产含义|
|---|---|---|---|---|---|
|`_fixture_marker`|离线推导|输入必须带合成标记|抛 `OfflineContractError`|CP#16|只限离线|
|`error`（信封）|离线推导|上游报错时不生成业务报告|抛 `OfflineContractError`|CP#14、CP#15|真实错误形态 UNKNOWN|
|`items`、`total`|离线推导|`total` 必须是整数且不小于行数|抛 `OfflineContractError`|CP#01、CP#17|UNKNOWN|
|`customer_id`|离线推导|必填|抛 `OfflineContractError`|CP#01、CP#18|UNKNOWN|
|`customer_name`|离线推导|可选，缺失保持 `None`|非字符串时抛 `OfflineContractError`|CP#01、BR#07、CP#25|UNKNOWN|

## 5. 映射配置与客户对应表（`compat.py`）

|字段|分类|责任与行为|失败行为|断言|生产含义|
|---|---|---|---|---|---|
|`mapping_evidence`|离线推导|只接受 `SYNTHETIC_TEST_FIELDS_ONLY`，不能升级成真实映射|抛 `OfflineContractError`|CP#22、BR#02|只限离线|
|`crosswalk.pairs`|待 owner|CRM 与 OTOBO 客户只按显式对应关系关联|同一 OTOBO 客户对应多个 CRM 客户时抛错|CP#03、CP#19|真实对应关系 UNVERIFIED，来源和维护人 UNKNOWN|
|无对应关系的工单|离线推导|`customer_ref` 加保留前缀，进入未匹配清单，不按名称推断|所有相关客户转人工核实|CP#04、CP#05、BR#06、BR#11|UNKNOWN|
|字段状态守卫|离线推导|`require_verified` / `require_verified_for_readonly` 拒绝未核验字段（`OTOBO_FIELD_STATUS` 已统一为 `ticket_id`）|抛 `UnverifiedFieldError`|CRM#22、CRM#45、MS#06|受控只读模式前置门禁|

## 6. OTOBO 合成输入（`compat.py`）

这些字段全部是虚构标签，`mapping.py` 标为 `UNVERIFIED`。真实字段的 owner 是 P07，见顶层 [C-TICKET-001](../../../contracts/C-TICKET-001.md)；标准主干已由 `maintenance_service.py` 直接消费规范化 `Ticket` 序列，同时保留 `compat_bridge.otobo_tickets_to_compat_payload` 供黄金基准对照，不改动 `compat.py`。

|字段|分类|责任与行为|失败行为|断言|生产含义|
|---|---|---|---|---|---|
|`ticket_id`|待 owner|必填|抛 `OfflineContractError`|CP#02、CP#20|UNKNOWN|
|`otobo_customer_ref`|待 owner|经对应表换成 CRM 客户|同一工单指向不同客户时抛错|CP#03、CP#21|UNKNOWN|
|`state`|待 owner|按 `local_state_values` 映射，缺失或未映射时保持 `None`|告警 `state_unknown`，客户转人工核实|CP#06、CP#07|真实状态枚举 UNKNOWN|
|`priority`|待 owner|按 `local_priority_values` 映射，缺失或未映射时保持 `None`，不按高优先级处理|告警 `priority_unknown`，客户转人工核实|CP#08、CP#24|真实优先级枚举 UNKNOWN|
|`followup_on`|待 owner|缺失时保持 `None`，不推断逾期|告警 `followup_date_missing`|CP#09|真实字段是否存在 UNKNOWN|
|`updated_at`|待 owner|缺失时不当作最新数据|客户转人工核实|CP#23|真实格式 UNKNOWN，见发现 3|

## 7. 维保引擎（`followup_v0.py` 黄金基准与 `maintenance_service.py` 领域服务）

下列规则都是本项目的业务编排规则，不是 CordysCRM 或 OTOBO 的原生官方 SLA。`compatibility/followup_v0.py` 冻结作黄金基准，`maintenance_service.py` 与其保持一致（`MS#02`、`MS#03`）。

|字段或规则|分类|责任与行为|失败行为|断言|生产含义|
|---|---|---|---|---|---|
|`customer_id`（引擎）|离线推导|客户标识不允许重复|抛 `ValueError` / `MaintenanceContractError`|FU#12、MS#08|UNKNOWN|
|`customer_ref` 关联|离线推导|只按明确标识关联，不按名称匹配|进入未匹配清单|FU#04、FU#13、MS#01|UNKNOWN|
|同工单多版本|离线推导|完全相同的去重；内容不同的不自动选定|客户转人工核实|CP#10、CP#11、FU#06、FU#08、MS#03|UNKNOWN|
|`state`（引擎）|离线推导|词表为 open、pending、closed，其他值视为未知|客户转人工核实|FU#11、FU#15、MS#03|UNKNOWN|
|`priority`（引擎）|离线推导|词表为 high、normal、low，缺失不当作紧急|客户转人工核实|FU#05、MS#03|UNKNOWN|
|`followup_on`（引擎）|离线推导|当天到期不算逾期；未解决且日期已过算 P1|格式无效时转人工核实|FU#07、FU#10、FU#14、MS#03|UNKNOWN|
|已关闭但有跟进日期|离线推导|不自动判断|客户转人工核实|FU#16、MS#03|UNKNOWN|
|`updated_at`（引擎）|离线推导|超过 14 天视为较旧|客户转人工核实|FU#09、MS#03|阈值是否合理待 owner 确认|
|无关联工单|离线推导|不代表没有维保事项|客户转人工核实|CP#12、FU#04、MS#01|UNKNOWN|
|`priority` 输出等级|离线推导|P1-优先联系、待人工核实、P2-正常跟进、P3-暂不需跟进，排序固定|—|FU#01、FU#02、FU#03、FU#18、BR#04、MS#02|不是业务 SLA|
|报告文件|离线推导|输出 Markdown、CSV 和未匹配清单，不修改输入|—|FU#17、CP#13、MS#02、MS#07|默认离线，`READONLY_VERIFIED` 切换脱敏溯源|
|`mapping_evidence.json`|离线推导|按执行模式声明 `UNVERIFIED` 或 `VERIFIED_SCHEMA`|—|CP#13、MS#07|受双轨门禁控制|

## 8. 发现

代码行为均经合成数据与变异测试实测。发现 1–5 已完成代码侧收敛（`compatibility/` 黄金基准保持冻结不改以保留历史回归对照）；发现 6 仍待业务确认。

1. **多页客户被静默截断（已离线修复）。** 新增 `list_all_customers` 逐页读取至累计条数等于 `total`，桥接与 `maintenance_service.py` 均拒绝残缺页面（`CRM#25–34`、`BR#17–19`、`MS#02`、`MS#08`）。
2. **合成标记不能证明数据是合成的（已离线修复并扩展双轨门禁）。** `CustomerPage.source` 严格按传输精确类型判定；新增 `ExecutionMode.SYNTHETIC_OFFLINE`（默认）与 `ExecutionMode.READONLY_VERIFIED`（要求 `require_verified_for_readonly` + `ReadonlyTransport` + 脱敏溯源，`CRM#38–41`、`CRM#46`、`BR#15–16`、`MS#05–07`）。
3. **带时间的日期格式（已新增受控配置开关）。** 冻结黄金基准 `followup_v0.py` 保持仅接受 `YYYY-MM-DD`（`FU#24–25`）；新领域服务 `maintenance_service.py` 与 P07 `OTOBOAdapter` 默认同样保持严格 `YYYY-MM-DD`，并支持显式开启 `normalize_iso_timestamps=True`（及 `timestamp_tz` 时区转换，无偏移时间戳在指定时区时保持 Fail-Closed 转人工核实，`MS#04`、`OTOBO#32`）。
4. **HTTP 暂态错误与契约漂移混同（已拆分修复）。** HTTP `429`、`502`、`503` 现抛出独立的 `TransientUpstreamError(TransportError)`（翻页中途同样立即中止），与 `401/403/404/500` 等抛出的 `ContractDriftError` 明确区分（`CRM#42–43`）。
5. **纯空白客户名未判空（已统一判空修复）。** `CordysCRMAdapter`、`compat_bridge.py` 与 `maintenance_service.py` 统一将 `""`、`"   "`、`"\t\n"` 归一为 `None`，报告输出 `[未提供名称]`（`CRM#44`、`BR#28`、`MS#01`；冻结 `followup_v0.py` 单测 `FU#26` 原样保留）。
6. **详情接口读取闭环（已补齐代码路径，生产扩展字段待确认）。** `CordysCRMAdapter.get_customer` 已实现完整读取、来源标记与响应 ID 一致性校验，并通过可选参数 `include_customer_details=True` / `customer_details` 接入 `maintenance_service.py`（列表缺失客户名时补全，列表与详情名称冲突时拒收，`CRM#47`、`HD#06–07`）；真实生产是否需拉取维保合同等扩展字段见 [docs/PRODUCTION_READINESS.md](../../../docs/PRODUCTION_READINESS.md) 清单 A4。

## 9. 失败路径的断言覆盖

下列失败路径原先没有断言，现在都有合成测试。测试名中的 `s9_N` 对应本节第 N 条。

|条|失败路径|覆盖测试|
|---|---|---|
|1|`list_request` 的 `current` 或 `pageSize` 小于 1|CRM#23、CRM#24|
|2|桥接层拒绝非 `CustomerPage` 输入和未标记的映射|BR#13、BR#14|
|3|兼容层拒绝非字符串的可选字段|CP#25、CP#26|
|4|兼容层拒绝重复的 CRM 客户 ID 和占用保留前缀的客户 ID|CP#27、CP#28|
|5|对应表的 `rule_evidence`、`source_note` 不符，或者指向不存在的 CRM 客户|CP#29、CP#30、CP#31|
|6|映射配置的目标状态或优先级不在本地词表内|CP#32、CP#33|
|7|引擎对未来更新时间的处理，以及 14 天阈值的边界。14 天为 P2，15 天为待人工核实|FU#19、FU#20、FU#21、FU#22|

引擎的「工单标识缺失」分支经兼容层无法到达（CP#20 已提前拒绝），只有直接调用引擎才会触发。这个分支由 FU#23 覆盖。

**核对结果**　实际行为与本节描述一致，没有需要记录的差异。

**测试有效性**　在一次性副本里逐项破坏对应检查，共 25 处，每处都让目标测试失败。这项核对不改变产品代码，脚本未提交。

## 10. 待 owner 确认

1. owner 已决定报告必须覆盖全部客户（2026-11-04）。CRM 的真实分页行为、单页上限，以及 500 页的上限是否合适，仍待确认。
2. 受控只读路径（`ExecutionMode.READONLY_VERIFIED`）与脱敏 `provenance` 格式（`readonly_verified:CRM/<id> ; readonly_verified:OTOBO/<ids>`）已在 `maintenance_service.py` 预留落地；是否满足内部审计要求见 [docs/PRODUCTION_READINESS.md](../../../docs/PRODUCTION_READINESS.md) 清单 A8。
3. 真实工单的状态、优先级枚举和时间格式，由 P07 通过 [C-TICKET-001](../../../contracts/C-TICKET-001.md) 确认。
4. 客户对应表的来源和维护人。
5. 14 天阈值、P1/P2/P3 规则是否符合业务要求。
6. `evidence/crm_openapi_20261028.json` 的归档位置，以便复核「源 schema」结论。
