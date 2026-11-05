# P05 Backlog

| 顺序 | 状态 | 工作 | 验收证据 |
|---|---|---|---|
| 1 | DONE（PR #1 已合并，e73795c；待独立复核） | 用当前合成样例列出 CRM→维保数据流各字段责任与失败行为 | 每项结论对应模块/测试名；真实字段的未核实项写 UNKNOWN。见 [docs/FIELD_RESPONSIBILITY.md](docs/FIELD_RESPONSIBILITY.md) |
| 1a | DONE（待 PR 合并与独立复核） | 为字段责任表第 9 节的失败路径和引擎「工单标识缺失」分支补合成测试 | 只加测试，每条都由测试覆盖并经破坏性核对。第 8 节的发现不在此项修复 |
| 2 | OPEN | 与 P07 对齐候选 C-TICKET-001 数据边界 | 提供方、消费者、版本号、合成样例与异常闭环经双方审核 |
| 3 | BLOCKED | 选定 Companies Skills 上游及 Wiki.js 自有扩展 | 经 owner 审核的自有源码、许可证、提交标识和脱敏资料边界 |
| 4 | BLOCKED | 核验真实部署来源 | 取得批准的非秘密 SOURCE/BUILD/IMAGE/CONTAINER 对应证据 |
