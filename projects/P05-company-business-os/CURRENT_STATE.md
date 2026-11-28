# P05 当前状态

| 状态 | 范围与证据 |
|---|---|
| PASS | 本次独立离线运行 CRM 适配/字段守卫/桥接与领域服务 `75` 项、兼容层黄金基准 `33` 项、维保跟进黄金基准 `26` 项，共 `134` 项（全仓含 P07 共 `153` 项）。参见仓库根验证入口。 |
| CLOSED | 本轮精选离线源码与合成测试的本地整理；来源和改动位置已入逐文件清单。 |
| PASS | 2026-11-04 由 Claude 在输入 `cdbe079` 上完成 [字段责任表](docs/FIELD_RESPONSIBILITY.md)，47 行都定位到现有断言。`python -B tools/check_offline.py` 退出码 0，P05 三组 26、18、24 项全部通过（CPython 3.12.10）。只改文档，未改代码。已独立复核。 |
| PASS | 2026-11-04 由 Claude 在输入 `f245687` 上为字段责任表第 9 节的 7 条失败路径和引擎「工单标识缺失」分支补了 18 项合成测试，只加测试，未改产品代码。`python -B tools/check_offline.py` 退出码 0，四组 30、23、33、8 项，共 94 项通过（CPython 3.12.10）。在一次性副本里破坏对应检查 25 处，目标测试都失败。已独立复核。 |
| PASS | 2026-11-04 由 Claude 在输入 `0025c5f` 上按 owner 决定离线修复字段责任表的发现 1、2：新增 `list_all_customers` 和 `build_report_from_crm`，桥接层只接受合成夹具和离线传输来源。`python -B tools/check_offline.py` 退出码 0，四组 54、23、33、8 项，共 118 项通过（CPython 3.12.10）。只用合成数据，已独立复核。 |
| PASS | 2026-11-17 由 Antigravity 在输入 `02e1bbb` 上独立复核字段责任表（49 行、96 处断言引用）、第 8 节 6 项发现、第 9 节失败路径测试及发现 1、2 的离线修复。`python -B tools/check_offline.py` 退出码 0，四组 54、23、33、8 项，共 118 项通过（CPython 3.11.2）；在临时副本中破坏对应检查 30 处，目标测试均失败。 |
| PASS | 2026-11-17 至 2026-11-23 完成短期目标架构初稿、与 P07 的候选 `C-TICKET-001` 离线桥接（`BR#22–27`）、发现 3–5 特征断言及 D2/D3 候选契约与生产解阻塞清单初稿（输入 `02e1bbb` → `f5e2e31`，全仓 139 项通过）。 |
| PASS | 2026-11-27 由 Antigravity 在输入 `149ab84` 上落地四项架构收敛与优化：① 顶层收拢 [docs/ARCHITECTURE.md](../../docs/ARCHITECTURE.md)、[docs/PRODUCTION_READINESS.md](../../docs/PRODUCTION_READINESS.md) 与 [contracts/](../../contracts/README.md)（`C-TICKET-001` / `C-HANDOVER-001` / `C-DELIVERY-001`）；② 在保持 `compatibility/`（`26 + 33 = 59` 项测试）一字未改作黄金基准的前提下，新增 `maintenance_service.py` 直接消费 `CustomerPage + list[Ticket] + Crosswalk`，消除 `demo_*` 二次绕路并验证全场景与黄金基准输出一致（`MS#01–03`）；③ 预留 `ExecutionMode.SYNTHETIC_OFFLINE`（默认 `OfflineTransport` 断网锁）与 `READONLY_VERIFIED`（要求 `require_verified_for_readonly` + `ReadonlyTransport` + 脱敏 `readonly_verified:...` 溯源，`MS#05–07`、`CRM#45–46`）；④ 拆分 HTTP `429/502/503` 为 `TransientUpstreamError`（`CRM#42–43`）、支持受控 ISO-8601 时间戳归一化开关（`MS#04`）、统一纯空白客户名判空为 `None` → `[未提供名称]`（`CRM#44`、`BR#28`）、统一 `mapping.py` 的 `ticket_id` 键名（`CRM#45`）。`python -B tools/check_offline.py` 退出码 0，四组 `75 + 26 + 33 + 19 = 153` 项通过（CPython 3.12）；一次性隔离副本 31 处破坏性变异全部被测试捕获（`31/31`）。待另一 Agent 独立复核。 |
| OPEN | 真实 CRM 的分页行为、生产时间戳时区、客户详情扩展字段（发现 6）、Company Hermes、D2/D3 真实源系统归属和 Wiki.js 自有扩展待按 [顶层生产就绪清单](../../docs/PRODUCTION_READINESS.md) 由 Owner 确认。 |
| BLOCKED | 当前 CRM/OTOBO 生产契约与 NAS 构建/镜像/容器来源链尚未核验；仓库默认锁定 `SYNTHETIC_OFFLINE` 与 `OfflineTransport`。 |

历史决定包括使用显式 `Crosswalk`，缺失对应关系进入人工复核；自有 OTOBO 适配器单一落点为 P07；严格保持仅 Company 业务单线。先前及本次合成回归只覆盖离线与只读门禁替身场景。
