# Company OS

本仓保存公司业务线（严格仅限 `Company` 域）三个项目的自有资产、顶层架构与跨项目契约。一次任务选择一个 Project ID，按顶层文档与该项目的 `CURRENT_STATE.md`、`NEXT_ACTIONS.md` 接续工作。

**顶层入口**：[系统架构与数据流](docs/ARCHITECTURE.md) · [生产就绪与解阻塞清单](docs/PRODUCTION_READINESS.md) · [顶层契约目录](contracts/README.md)（[C-TICKET-001](contracts/C-TICKET-001.md) · [C-HANDOVER-001](contracts/C-HANDOVER-001.md) · [C-DELIVERY-001](contracts/C-DELIVERY-001.md)）

| 项目 | 当前可用资产 | 接棒入口 |
|---|---|---|
| P05 Company Business OS | CordysCRM 适配、无 `demo_*` 绕路的领域编排服务（`maintenance_service.py`）、`SYNTHETIC_OFFLINE`/`READONLY_VERIFIED` 双轨门禁与 `compatibility/` 黄金基准 | [项目档案](projects/P05-company-business-os/PROJECT.md) · [当前状态](projects/P05-company-business-os/CURRENT_STATE.md) · [字段责任表](projects/P05-company-business-os/docs/FIELD_RESPONSIBILITY.md) · [下一步](projects/P05-company-business-os/NEXT_ACTIONS.md) |
| P07 公司售后服务系统 | OTOBO 查询/详情请求描述（含前导 `/` 校验与 URL 编码）、受控 ISO 时间戳归一化开关、显式客户关联护栏与 `C-TICKET-001` 提供方实现 | [项目档案](projects/P07-after-sales-otobo/PROJECT.md) · [当前状态](projects/P07-after-sales-otobo/CURRENT_STATE.md) · [C-TICKET-001 契约](contracts/C-TICKET-001.md) · [下一步](projects/P07-after-sales-otobo/NEXT_ACTIONS.md) |
| P08 公司内容运营 | 能碳讲座与直播范围、五阶段内容资产登记模板草案及待补许可档案（对齐 `D5 知识运营域`） | [项目档案](projects/P08-company-content-operations/PROJECT.md) · [当前状态](projects/P08-company-content-operations/CURRENT_STATE.md) · [登记模板](projects/P08-company-content-operations/docs/CONTENT_ASSET_REGISTRY_TEMPLATE.md) · [下一步](projects/P08-company-content-operations/NEXT_ACTIONS.md) |

从仓库根运行 `python -B tools/check_offline.py`。只需 Python 3.11+ 标准库。四组测试使用固定合成样例与只读门禁替身，共覆盖 `153` 个用例（P05 三组 `75 + 26 + 33`，其中 `26 + 33` 为冻结 `compatibility/` 黄金基准；P07 一组 `19`）。

[导入来源](provenance/SOURCE_HISTORY.md) 和 [逐文件清单](provenance/source-imports.json) 记录源 Git 版本、选择范围和路径调整。业务授权、数据所有者和生产来源链仍按 [生产就绪清单](docs/PRODUCTION_READINESS.md) 核实。
