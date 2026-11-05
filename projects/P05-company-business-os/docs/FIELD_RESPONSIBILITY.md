# P05｜CRM→维保数据流字段责任表

- 任务：BACKLOG 第 1 项
- 输入版本：company-os `cdbe079`
- 状态：待复核。本表由 Claude 编写，需要熟悉契约的另一 Agent 复核。
- 依据：现有代码、测试和合成样例。本表不证明任何生产行为。
- 断言补充：2026-11-04 在输入 `f245687` 上为第 9 节的失败路径补了测试，只加测试，未改产品代码。

## 数据流

```text
CRM 响应 → crm_adapter（规范化） → compat_bridge（转形） → compat（校验与映射） → followup_v0（排序与报告）
                                                              ↑
                             OTOBO 合成记录、mapping、crosswalk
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

## 2. CRM 响应规范化（`crm_adapter.py`）

|字段|分类|责任与行为|失败行为|断言|生产含义|
|---|---|---|---|---|---|
|`list`|源 schema|必须是数组|缺失或类型错误时抛错|CRM#04|UNKNOWN|
|`items`（历史别名）|离线推导|不接受，出现即拒绝|抛 `ContractDriftError`|CRM#05、BR#10|UNKNOWN|
|`total`|离线推导|字段来自 schema；「必须是整数且不小于行数」是离线规则|抛 `ContractDriftError`|CRM#08|与分页的关系 UNKNOWN|
|`list[].id`|离线推导|schema 中列表项 `id` 非必填（`CRM_FIELD_REQUIREDNESS`），适配器要求必填|整页拒绝|CRM#06、BR#08|真实是否会缺失 UNKNOWN|
|`list[].id` 唯一性|离线推导|同一页不允许重复|整页拒绝|CRM#07、BR#09|UNKNOWN|
|`list[].name`|源 schema|可选，缺失保持 `None`，不补默认值|非字符串时抛错|CRM#09、BR#07|UNKNOWN|
|响应 `current`、`pageSize`|源 schema|可选，透传到 `CustomerPage`|非整数时抛错|CRM#04|UNKNOWN|
|详情 `id`|源 schema|必填|抛 `ContractDriftError`|CRM#10|UNKNOWN|
|详情 `name`|源 schema|可选|非字符串时抛错|CRM#10|UNKNOWN|
|HTTP 状态|离线推导|只接受 200|抛 `ContractDriftError`|CRM#13|错误码语义 UNKNOWN|

## 3. 桥接（`compat_bridge.py`）

|字段|分类|责任与行为|失败行为|断言|生产含义|
|---|---|---|---|---|---|
|`id`→`items[].id`、`name`→`items[].name`|离线推导|把规范化页面转成兼容层输入，`name` 保持 `None`|非 `CustomerPage` 时抛 `TypeError`|BR#01、BR#07、BR#13|UNKNOWN|
|`crm_fields`|离线推导|把合成映射的 CRM 字段换成 `id`、`name`，其余映射不变|未标记的映射抛 `ValueError`|BR#02、BR#14|UNKNOWN|
|`_fixture_marker`|离线推导|桥接层给输出加合成标记|—|BR#01|**见发现 2**|
|`total`|离线推导|原样传递|—|BR#01|**见发现 1**|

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
|字段状态守卫|离线推导|`require_verified` 拒绝未核验字段|抛 `UnverifiedFieldError`|CRM#22|只限离线|

## 6. OTOBO 合成输入（`compat.py`）

这些字段全部是虚构标签，`mapping.py` 标为 `UNVERIFIED`。真实字段的 owner 是 P07，见 C-TICKET-001。

|字段|分类|责任与行为|失败行为|断言|生产含义|
|---|---|---|---|---|---|
|`ticket_id`|待 owner|必填|抛 `OfflineContractError`|CP#02、CP#20|UNKNOWN|
|`otobo_customer_ref`|待 owner|经对应表换成 CRM 客户|同一工单指向不同客户时抛错|CP#03、CP#21|UNKNOWN|
|`state`|待 owner|按 `local_state_values` 映射，缺失或未映射时保持 `None`|告警 `state_unknown`，客户转人工核实|CP#06、CP#07|真实状态枚举 UNKNOWN|
|`priority`|待 owner|按 `local_priority_values` 映射，缺失或未映射时保持 `None`，不按高优先级处理|告警 `priority_unknown`，客户转人工核实|CP#08、CP#24|真实优先级枚举 UNKNOWN|
|`followup_on`|待 owner|缺失时保持 `None`，不推断逾期|告警 `followup_date_missing`|CP#09|真实字段是否存在 UNKNOWN|
|`updated_at`|待 owner|缺失时不当作最新数据|客户转人工核实|CP#23|真实格式 UNKNOWN，见发现 3|

## 7. 维保引擎（`followup_v0.py`）

下列规则都是本项目的演示规则，不是 CordysCRM 或 OTOBO 的业务字段、状态或 SLA。

|字段或规则|分类|责任与行为|失败行为|断言|生产含义|
|---|---|---|---|---|---|
|`customer_id`（引擎）|离线推导|客户标识不允许重复|抛 `ValueError`|FU#12|UNKNOWN|
|`customer_ref` 关联|离线推导|只按明确标识关联，不按名称匹配|进入未匹配清单|FU#04、FU#13|UNKNOWN|
|同工单多版本|离线推导|完全相同的去重；内容不同的不自动选定|客户转人工核实|CP#10、CP#11、FU#06、FU#08|UNKNOWN|
|`state`（引擎）|离线推导|词表为 open、pending、closed，其他值视为未知|客户转人工核实|FU#11、FU#15|UNKNOWN|
|`priority`（引擎）|离线推导|词表为 high、normal、low，缺失不当作紧急|客户转人工核实|FU#05|UNKNOWN|
|`followup_on`（引擎）|离线推导|当天到期不算逾期；未解决且日期已过算 P1|格式无效时转人工核实|FU#07、FU#10、FU#14|UNKNOWN|
|已关闭但有跟进日期|离线推导|不自动判断|客户转人工核实|FU#16|UNKNOWN|
|`updated_at`（引擎）|离线推导|超过 14 天视为较旧|客户转人工核实|FU#09|阈值是否合理待 owner 确认|
|无关联工单|离线推导|不代表没有维保事项|客户转人工核实|CP#12、FU#04|UNKNOWN|
|`priority` 输出等级|离线推导|P1-优先联系、待人工核实、P2-正常跟进、P3-暂不需跟进，排序固定|—|FU#01、FU#02、FU#03、FU#18、BR#04|不是业务 SLA|
|报告文件|离线推导|输出 Markdown、CSV 和未匹配清单，不修改输入|—|FU#17、CP#13|只限离线|
|`mapping_evidence.json`|离线推导|声明跨系统客户关联为 `UNVERIFIED`|—|CP#13|只限离线|

## 8. 发现

代码行为都用合成数据实测过。除特别说明外，都没有现成断言保护。本任务没有修改代码。

1. **多页客户被静默截断（风险最高）。** `list_customers` 只取一页，桥接层又丢弃 `current`、`pageSize`，兼容层只要求 `total` 不小于行数。实测 `total` 为 100、页内 2 条时，报告只有 2 行，也没有任何关于分页的告警。接到真实 CRM 后，报告会漏客户，看起来却完全正常。
2. **合成标记不能证明数据是合成的。** `crm_page_to_compat_payload` 给任何 `CustomerPage` 都加上 `COMPANY_OS_SYNTHETIC_ONLY_V0`，所以兼容层的标记检查对桥接输入没有作用，真实客户数据也能通过，报告的 `provenance` 仍写 `synthetic:CRM/…`。BR#01 断言了加标记这一行为，但没有覆盖这个后果。
3. **带时间的日期会全部转人工。** `_date` 只接受 `YYYY-MM-DD`。实测 `2026-10-26 12:00:00` 被当作「更新时间缺失/无效」，跟进日期同理。这个失败方向是安全的，但如果真实工单带时分秒，所有客户都会变成待人工核实。真实格式 UNKNOWN。
4. **HTTP 错误被归类为契约漂移。** 实测 503 抛 `ContractDriftError`，调用方无法区分服务暂不可用和接口真的变了。CRM#13 只断言了 500 的情况。
5. **纯空白的客户名不算缺失。** 实测 `name` 为三个空格时一路保留到报告，不显示「[未提供名称]」。
6. **详情接口没有接入流程。** `detail_request` 和 `normalize_detail_response` 存在，但适配器没有调用它们的方法，维保流程只使用列表。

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

1. CRM 的真实分页行为，以及报告是否必须覆盖全部客户（发现 1）。
2. 桥接路径接入真实数据前，如何区分合成数据和真实数据（发现 2）。
3. 真实工单的状态、优先级枚举和时间格式，由 P07 通过 C-TICKET-001 确认。
4. 客户对应表的来源和维护人。
5. 14 天阈值、P1/P2/P3 规则是否符合业务要求。
6. `evidence/crm_openapi_20261028.json` 的归档位置，以便复核「源 schema」结论。
