# P05 · Company Business OS

**使命与建设原因**　将 CRM、维保跟进和企业 Skills 使用的业务规则整理成可追溯的自有实现。客户标识、字段来源、异常与人工复核须有明确语义，避免按名称猜测客户归属。

**业务目标**　面向公司业务线四层五域架构（`Sales Agent` / `Project Agent` / `Technical Agent` 三角色协同 → `Company Hermes` 调度中枢 → `D1–D5` 五域业务数据底座 → `CordysCRM` / `OTOBO` / `Wiki.js` / 档案与数据库基础设施，覆盖从商机跟进、签约交接、项目运营、施工执行、验收交付、售后维护到归档总结的 7 步闭环，见顶层 [系统架构](../../docs/ARCHITECTURE.md) 与 [契约目录](../../contracts/README.md)），支持客户列表/详情、维保待办及跨系统关联。输出分别标示明确关联、缺失信息和待人工确认的数据。严格仅限 Company 业务域，完全排除个人线路。Company Hermes、企业 Skills、Wiki.js 自有扩展的生产范围仍由业务 owner 确认。

**技术架构**　`modules/cordyscrm-integration/adapters/` 保存 Python CRM 请求描述、响应规范化、可注入 transport（默认 `OfflineTransport` 断网锁，预留 `ReadonlyTransport` 只读门禁）与字段守卫；`modules/cordyscrm-integration/maintenance_service.py` 作为干净领域编排主干，直接消费 `CustomerPage + list[Ticket] + Crosswalk` 并区分 `SYNTHETIC_OFFLINE` 与 `READONLY_VERIFIED` 双轨模式；`compatibility/` 保留作不可变黄金回归基准。

**来源与版本**　R1 基线 `f467f9a17ef2ca1fdba8d3ddb9b33fdb68f59ae3`，R2 源码按 [清单](../../provenance/source-imports.json) 中的 hash 定位。运行部署与生产权威源码 UNKNOWN。owner UNKNOWN。

[当前状态](CURRENT_STATE.md) · [Backlog](BACKLOG.md) · [下一步](NEXT_ACTIONS.md) · [开发指令](CLAUDE.md) · [字段责任表](docs/FIELD_RESPONSIBILITY.md) · [顶层架构](../../docs/ARCHITECTURE.md) · [生产就绪清单](../../docs/PRODUCTION_READINESS.md)
