# P05 Backlog

| 顺序 | 状态 | 工作 | 验收证据 |
|---|---|---|---|
| 1 | DONE（company-os#1；已独立复核） | 用当前合成样例列出 CRM→维保数据流各字段责任与失败行为 | 每项结论对应模块/测试名；真实字段的未核实项写 UNKNOWN。见 [docs/FIELD_RESPONSIBILITY.md](docs/FIELD_RESPONSIBILITY.md) |
| 1a | DONE（company-os#3；已独立复核） | 为字段责任表第 9 节的失败路径和引擎「工单标识缺失」分支补合成测试 | 只加测试，每条都由测试覆盖并经破坏性核对 |
| 1b | DONE（company-os#4；已独立复核） | 离线修复字段责任表的发现 1、2：自动翻页取全部客户，桥接层只接受明确的合成来源 | 多页读取和每种报错都有合成测试。只用合成数据，真实 CRM 分页未验证 |
| 2 | DONE（company-os#10 & #14；已独立复核） | 与 P07 对齐候选 [C-TICKET-001](../../contracts/C-TICKET-001.md) 数据边界 | 在 `compat_bridge.py` 与 `maintenance_service.py` 消费 P07 规范化 `Ticket` 序列，统一 `mapping.py` 的 `ticket_id` 键名 |
| 2a | DONE（company-os#14；已独立复核） | 消除 `demo_*` 二次绕路、预留双轨执行模式并统一适配器边界 | `maintenance_service.py`、双轨门禁、`TransientUpstreamError`、受控 ISO 时间戳开关与空白客户名判空经独立复核通过（见 [独立复核记录](../../docs/INDEPENDENT_REVIEW_LOG.md)） |
| 2b | DONE（待独立复核） | 落地 D2/D3 候选契约离线校验、转维保衔接与 CRM 详情读取闭环 | 新增 `handover_delivery_service.py`（`HD#01–07`）、`CordysCRMAdapter.get_customer`（`CRM#47`）与全仓离线 CI 守卫（`RG#01–04`）；`172` 项测试与 `24/24` 变异核对通过 |
| 3 | BLOCKED | 选定 Companies Skills 上游及 Wiki.js 自有扩展 | 经 owner 审核的自有源码、许可证、提交标识和脱敏资料边界（见 [docs/PRODUCTION_READINESS.md](../../docs/PRODUCTION_READINESS.md)） |
| 4 | BLOCKED | 核验真实部署来源 | 取得批准的非秘密 SOURCE/BUILD/IMAGE/CONTAINER 对应证据（见 [docs/PRODUCTION_READINESS.md](../../docs/PRODUCTION_READINESS.md) 清单 D） |
