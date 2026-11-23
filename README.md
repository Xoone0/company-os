# Company OS

本仓保存三个独立项目的自有资产。一次任务选择一个 Project ID，按该项目的 CURRENT_STATE 和 NEXT_ACTIONS 接续工作。

| 项目 | 当前可用资产 | 接棒入口 |
|---|---|---|
| P05 Company Business OS | 离线 CRM 适配、C-TICKET-001 报告桥接、兼容层、维保跟进引擎、目标架构与 D2/D3 候选契约 | [项目档案](projects/P05-company-business-os/PROJECT.md) · [目标架构](projects/P05-company-business-os/docs/TARGET_ARCHITECTURE.md) · [生产解阻塞清单](projects/P05-company-business-os/docs/PRODUCTION_UNBLOCKING_CHECKLIST.md) · [下一步](projects/P05-company-business-os/NEXT_ACTIONS.md) |
| P07 公司售后服务系统 | 离线 OTOBO 查询描述、合成响应转换、候选 C-TICKET-001 契约草案与显式客户关联护栏 | [项目档案](projects/P07-after-sales-otobo/PROJECT.md) · [候选契约](projects/P07-after-sales-otobo/docs/C_TICKET_001_CANDIDATE.md) · [下一步](projects/P07-after-sales-otobo/NEXT_ACTIONS.md) |
| P08 公司内容运营 | 能碳讲座与直播范围、五阶段内容资产登记模板草案及待补许可档案 | [项目档案](projects/P08-company-content-operations/PROJECT.md) · [登记模板](projects/P08-company-content-operations/docs/CONTENT_ASSET_REGISTRY_TEMPLATE.md) · [下一步](projects/P08-company-content-operations/NEXT_ACTIONS.md) |

从仓库根运行 `python -B tools/check_offline.py`。只需 Python 3.11+ 标准库。四组测试使用固定合成样例，共覆盖 139 个用例（P05 三组 `62 + 26 + 33`，P07 一组 `18`）。

[导入来源](provenance/SOURCE_HISTORY.md) 和 [逐文件清单](provenance/source-imports.json) 记录源 Git 版本、选择范围和路径调整。业务授权、数据所有者和生产来源链仍按项目分别核实。
