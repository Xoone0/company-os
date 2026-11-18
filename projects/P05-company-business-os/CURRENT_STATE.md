# P05 当前状态

| 状态 | 范围与证据 |
|---|---|
| PASS | 本次独立离线运行 CRM 适配/字段守卫与桥接 60 项、兼容层 33 项、维保跟进 23 项，共 116 项。参见仓库根验证入口。 |
| CLOSED | 本轮精选离线源码与合成测试的本地整理；来源和改动位置已入逐文件清单。 |
| PASS | 2026-11-04 由 Claude 在输入 `cdbe079` 上完成 [字段责任表](docs/FIELD_RESPONSIBILITY.md)，47 行都定位到现有断言。`python -B tools/check_offline.py` 退出码 0，P05 三组 26、18、24 项全部通过（CPython 3.12.10）。只改文档，未改代码。待独立复核。 |
| PASS | 2026-11-04 由 Claude 在输入 `f245687` 上为字段责任表第 9 节的 7 条失败路径和引擎「工单标识缺失」分支补了 18 项合成测试，只加测试，未改产品代码。`python -B tools/check_offline.py` 退出码 0，四组 30、23、33、8 项，共 94 项通过（CPython 3.12.10）。在一次性副本里破坏对应检查 25 处，目标测试都失败。待独立复核。 |
| PASS | 2026-11-04 由 Claude 在输入 `0025c5f` 上按 owner 决定离线修复字段责任表的发现 1、2：新增 `list_all_customers` 和 `build_report_from_crm`，桥接层只接受合成夹具和离线传输来源。`python -B tools/check_offline.py` 退出码 0，四组 54、23、33、8 项，共 118 项通过（CPython 3.12.10）。只用合成数据，待独立复核。 |
| PASS | 2026-11-18 在输入 `02e1bbb` 上完成与 P07 的候选 `C-TICKET-001`（`v0.1-candidate`）离线桥接对齐：在 `compat_bridge.py` 新增 `otobo_tickets_to_compat_payload` 并支持 `build_report_from_adapter` / `build_report_from_crm` 直接消费 P07 规范化 `Ticket` 序列，补充 6 项合成测试（`BR#22–27`），未修改 `compat.py` 或 `followup_v0.py`。`python -B tools/check_offline.py` 退出码 0，四组 60、23、33、8 项，共 124 项通过（CPython 3.11.2）；一次性副本破坏 15 处分支均被目标测试拦截。 |
| OPEN | 字段责任表的发现 3 至 6 未修改。真实 CRM 的分页行为未验证，真实数据路径未设计，桥接层目前会拒绝真实来源。 |
| OPEN | Company Hermes、CRM 生产集成和 Wiki.js 自有扩展的受权来源与归属。 |
| BLOCKED | 当前 CRM/OTOBO 生产契约与 NAS 构建/镜像/容器来源链尚未核验；生产兼容性 UNKNOWN。 |

历史决定包括使用显式 crosswalk，缺失对应关系进入人工复核；自有 OTOBO 适配器单一落点为 P07；公司领域与个人知识数据隔离。先前报告的合成回归只覆盖离线场景。
