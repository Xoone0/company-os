# Workflow MCP 现场接口摘录

2026-11-29 在 FNOS 使用既有服务授权核对 `tools/list` 和只读 `wf_capabilities`。本页仅保留工具签名、阶段和角色词表。用于 [Track 1A 候选契约](../contracts/C-DELIVERABLE-001.md) 的沙箱联调。

| 工具 | 必填参数 | 可选参数 | 行为 |
|---|---|---|---|
| `wf_capabilities` | 无 | 无 | 只读，返回角色、阶段、转换与阶段负责人 |
| `wf_project_get` | `project_id` | 无 | 只读，返回指定项目 |
| `wf_deliverables` | `project_id` | `stage` | 只读，按项目查询登记交付物 |
| `wf_deliverable_add` | `project_id`、`name`、`role` | `path`、`note`、`status`、`stage`、`actor` | 既有写工具，`status` 枚举 `ready` 和 `waived` |

已列参数的现场类型均为字符串。默认与技术档案的工具白名单均无 `wf_deliverable_add`。

| 阶段顺序 | 能力接口报告的负责人角色 |
|---|---|
| `signed` | `sales` |
| `contract_check` | `project` |
| `project_created` | `project` |
| `handoff` | `sales` |
| `planning` | `project` |
| `dispatched` | `technical` |
| `executing` | `technical` |
| `writeback` | `project` |
| `acceptance` | `project` |
| `closed` | `boss` |

## 方案 A 交接边界

- 已确认网关使用服务级 Bearer。现有工具的 `role` 和 `actor` 是客户端参数。后端如何绑定真实调用者及授权角色，仍需从服务端实现核验。
- 独立登记入口的服务端应固定 `status="ready"`，从已验证的上下文取得调用者身份。上下文缺失时拒绝请求。它的工具名和返回契约待实现后确认。
- 阶段负责人是能力接口的业务元数据。各阶段必交物目录和角色授权矩阵仍需确认，角色授权按 `DEC-06` 审批。豁免按 `DEC-03` 单独处理。
