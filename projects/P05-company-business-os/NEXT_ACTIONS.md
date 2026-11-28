# P05 下一项工作

顶层架构与契约收拢（[docs/ARCHITECTURE.md](../../docs/ARCHITECTURE.md)、[docs/PRODUCTION_READINESS.md](../../docs/PRODUCTION_READINESS.md)、[contracts/](../../contracts/README.md)）、无 `demo_*` 绕路的领域编排服务（`maintenance_service.py`）、`SYNTHETIC_OFFLINE` / `READONLY_VERIFIED` 双轨门禁及适配器边界细节收敛已完成，全仓 `153` 项测试与 `31/31` 破坏性变异核对通过。下一项可执行任务按顺序：

1. 交给熟悉契约的另一 Agent 独立复核顶层 [docs/ARCHITECTURE.md](../../docs/ARCHITECTURE.md)、[contracts/](../../contracts/README.md)、`maintenance_service.py`、双轨门禁及新增测试（`CRM#42–46`、`BR#28`、`MS#01–09`、`OTOBO#31–32`）。
2. 由业务 Owner 按 [docs/PRODUCTION_READINESS.md](../../docs/PRODUCTION_READINESS.md) 清单 A 与清单 D 回填脱敏证据与决策（覆盖真实 CRM 分页上限、生产时间戳标准时区、客户详情扩展字段、权威 `Crosswalk` 维护机制、D2/D3 真实源系统及 NAS 来源链）。
3. 待 P07 按清单 B 取得脱敏 OTOBO `GenericInterface` 契约与正式 SLA 证据后，通过受控沙箱验收 `ExecutionMode.READONLY_VERIFIED`。

部署与持久化信息在资料权利人提供授权摘要后补录。
