# P07 下一项工作

候选 C-TICKET-001 只读契约草案、「已由测试覆盖/仍需管理员证据」对照表及 `OTOBO#22–29` 失败路径测试已完成，见 [docs/C_TICKET_001_CANDIDATE.md](docs/C_TICKET_001_CANDIDATE.md)。下一项可执行任务按顺序：

1. 交给熟悉契约的另一 Agent 独立复核 [docs/C_TICKET_001_CANDIDATE.md](docs/C_TICKET_001_CANDIDATE.md) 和新增测试 `OTOBO#22–29`。先从仓库根运行 `python -B tools/check_offline.py`（P07 16 项应通过），抽查每条断言及第 3 节与 P05 的边界差异。
2. 与 P05 共同审核候选 `C-TICKET-001` 数据边界（对应 P05 BACKLOG 第 2 项），确认 P07→P05 的 OTOBO 离线桥接层与可选字段校验规则。

不需要连接任何生产端点。真实字段或 SLA 有待业务权利人提供脱敏材料后再补。
