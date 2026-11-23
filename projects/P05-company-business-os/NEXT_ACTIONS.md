# P05 下一项工作

字段责任表、第 9 节失败路径测试和发现 1、2 的离线修复已完成并经独立复核；发现 3–5 回归特征断言（`FU#24–26`、`CRM#42`、`BR#28`）、公司业务线短期目标架构、候选 `C-TICKET-001` 离线桥接（`BR#22–27`）、[D2/D3 候选契约](docs/D2_D3_CONTRACT_CANDIDATES.md) 与 [生产切换解阻塞清单](docs/PRODUCTION_UNBLOCKING_CHECKLIST.md) 已完成，待独立复核与 Owner 回填。下一项可执行任务按顺序：

1. 交给熟悉契约的另一 Agent 独立复核 [docs/TARGET_ARCHITECTURE.md](docs/TARGET_ARCHITECTURE.md)、[docs/D2_D3_CONTRACT_CANDIDATES.md](docs/D2_D3_CONTRACT_CANDIDATES.md)、候选 `C-TICKET-001` 离线桥接（`compat_bridge.py`、`BR#22–27`）及新增回归测试（`FU#24–26`、`CRM#42`、`BR#28`）。
2. 由 owner 按 [docs/PRODUCTION_UNBLOCKING_CHECKLIST.md](docs/PRODUCTION_UNBLOCKING_CHECKLIST.md) 清单 A 与清单 D 回填脱敏证据与决策（覆盖 [FIELD_RESPONSIBILITY.md](docs/FIELD_RESPONSIBILITY.md) 第 10 节、真实 CRM 分页上限、发现 3–6 处理策略、D2/D3 真实源系统及 Company Hermes / Wiki.js / NAS 来源链），在接入真实 CRM 前另立任务设计真实数据路径。
3. 待 P07 按清单 B 取得脱敏 OTOBO GenericInterface 契约与 SLA 证据后，将 `C-TICKET-001` 从合成候选升级为已核验字段映射。

部署与持久化信息在资料权利人提供授权摘要后补录。
