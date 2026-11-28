# P07 下一项工作

顶层 [contracts/C-TICKET-001.md](../../contracts/C-TICKET-001.md) 收拢、`OTOBOAdapter.get_request` 前导 `"/"` 校验与 URL 编码、受控 ISO 时间戳归一化开关（`OTOBO#31–32`）及 P05 `maintenance_service.py` 直连消费已完成。下一项可执行任务按顺序：

1. 交给熟悉契约的另一 Agent 独立复核顶层 [contracts/C-TICKET-001.md](../../contracts/C-TICKET-001.md)、`otobo_adapter.py` 边界加固（`OTOBO#31–32`）及 P05 侧领域编排直连测试（`MS#01–09`）。先从仓库根运行 `python -B tools/check_offline.py`（全仓 `153` 项、P07 `19` 项应全部通过）。
2. 按顶层 [docs/PRODUCTION_READINESS.md](../../docs/PRODUCTION_READINESS.md) 清单 B 收集 OTOBO `GenericInterface` 脱敏契约与正式售后 SLA 口径，解锁 `OTOBO_FIELD_STATUS` 的受控只读核验。

不需要连接任何生产端点。真实字段或 SLA 有待业务权利人提供脱敏材料后再补。
