# P07 下一项工作

候选 C-TICKET-001 只读契约草案与「已由测试覆盖/仍需管理员证据」对照表已完成，见 [docs/C_TICKET_001_CANDIDATE.md](docs/C_TICKET_001_CANDIDATE.md)。下一项可执行任务按顺序：

1. 交给熟悉契约的另一 Agent 独立复核 [docs/C_TICKET_001_CANDIDATE.md](docs/C_TICKET_001_CANDIDATE.md)。先从仓库根运行 `python -B tools/check_offline.py`，核对 `OTOBO#14–21` 断言及第 3 节与 P05 的边界差异。
2. 为第 3 节第 6 条列出的 `otobo_adapter.py` 未单独断言的失败分支补合成测试（可完全离线执行，不依赖管理员证据）。
3. 与 P05 共同审核候选 `C-TICKET-001` 数据边界（对应 P05 BACKLOG 第 2 项），确认是否建立 P07→P05 的 OTOBO 桥接层并收敛可选字段校验规则。

不需要连接任何生产端点。真实字段或 SLA 有待业务权利人提供脱敏材料后再补。
