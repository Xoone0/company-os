# P07 Backlog

| 顺序 | 状态 | 任务 | 验收标准 |
|---|---|---|---|
| 1 | DONE（company-os#7；待独立复核） | 将现有 8 项测试映射为只读契约草案 | 分出调用输入/输出/拒绝条件，示例均有合成标识，真实字段保持 UNKNOWN。见 [docs/C_TICKET_001_CANDIDATE.md](docs/C_TICKET_001_CANDIDATE.md) |
| 1a | DONE（company-os#7；待独立复核） | 为 `otobo_adapter.py` 全部失败路径与边界分支补合成测试 | 新增 `OTOBO#22–29` 共 8 项测试，未改产品代码，经 14 处破坏性变异核对全部捕获 |
| 2 | BLOCKED | 核对 GenericInterface 和自有定制 | owner 提供当前版本、经脱敏的操作/响应定义及来源记录 |
| 3 | BLOCKED | 建立 SLA 验收用例 | owner 确认优先级、响应/解决时限、暂停、升级及例外，随后用合成工单验证 |
