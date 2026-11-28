# P07 Backlog

| 顺序 | 状态 | 任务 | 验收标准 |
|---|---|---|---|
| 1 | DONE（company-os#7 & #14；已独立复核） | 将现有测试映射为只读契约并收拢至顶层 | 见顶层 [contracts/C-TICKET-001.md](../../contracts/C-TICKET-001.md) 与 [独立复核记录](../../docs/INDEPENDENT_REVIEW_LOG.md) |
| 1a | DONE（company-os#7 & #14；已独立复核） | 补齐适配器全部失败路径、URL 编码与受控时间戳测试 | `OTOBO#22–32` 经独立复核与变异测试验证 |
| 1b | DONE（待独立复核） | 补齐详情响应规范化 `normalize_get_response`、错误信封拒收与路径点段加固 | 新增 `OTOBO#33–34`（P07 共 `21` 项测试），经破坏性变异核对全部捕获 |
| 2 | BLOCKED | 核对 GenericInterface 和自有定制 | owner 按 [docs/PRODUCTION_READINESS.md](../../docs/PRODUCTION_READINESS.md) 清单 B1 提供当前版本、经脱敏的操作/响应定义及来源记录 |
| 3 | BLOCKED | 建立 SLA 验收用例 | owner 按清单 B2 确认优先级、响应/解决时限、暂停、升级及例外，随后用合成工单验证 |
