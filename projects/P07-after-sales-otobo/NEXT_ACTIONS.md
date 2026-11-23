# P07 下一项工作

候选 C-TICKET-001 只读契约草案、「已由测试覆盖/仍需管理员证据」对照表及 `OTOBO#22–29` 失败路径测试已完成，见 [docs/C_TICKET_001_CANDIDATE.md](docs/C_TICKET_001_CANDIDATE.md)。下一项可执行任务按顺序：

1. 交给熟悉契约的另一 Agent 独立复核 [docs/C_TICKET_001_CANDIDATE.md](docs/C_TICKET_001_CANDIDATE.md)、新增测试 `OTOBO#22–31` 及 P05 侧对应离线桥接（`company-os#10`、`BR#22–27`）。先从仓库根运行 `python -B tools/check_offline.py`（全仓 139 项、P07 18 项应通过），抽查每条断言及第 3 节与 P05 的边界差异。
2. 在 P05 侧已落地消费者离线桥接（`otobo_tickets_to_compat_payload`）的基础上，按 [生产解阻塞清单（清单 B）](../P05-company-business-os/docs/PRODUCTION_UNBLOCKING_CHECKLIST.md) 收集 OTOBO `GenericInterface` 脱敏契约、正式 SLA 及第 3 节第 2–5 项边界收敛决定。

不需要连接任何生产端点。真实字段或 SLA 有待业务权利人提供脱敏材料后再补。
