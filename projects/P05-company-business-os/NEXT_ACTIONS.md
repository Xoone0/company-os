# P05 下一项工作

字段责任表已完成，第 9 节的失败路径已有测试，发现 1、2 已离线修复，见 [docs/FIELD_RESPONSIBILITY.md](docs/FIELD_RESPONSIBILITY.md)。下一项可执行任务按顺序：

1. 交给熟悉契约的另一 Agent 复核字段责任表、新增测试和发现 1、2 的修复。先从仓库根运行 `python -B tools/check_offline.py`，抽查每行断言，并核对第 8 节的发现。
2. 由 owner 决定第 10 节的待确认事项。接入真实 CRM 前，要验证真实分页行为，并另立任务设计真实数据路径。
3. 与 P07 对齐候选 C-TICKET-001 数据边界，见 BACKLOG 第 2 项。

部署与持久化信息在资料权利人提供授权摘要后补录。
