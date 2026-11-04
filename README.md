# Company OS

本仓保存三个独立项目的自有资产。一次任务选择一个 Project ID，按该项目的 CURRENT_STATE 和 NEXT_ACTIONS 接续工作。

| 项目 | 当前可用资产 | 接棒入口 |
|---|---|---|
| P05 Company Business OS | 离线 CRM 适配、报告桥接、兼容层和维保跟进引擎 | [项目档案](projects/P05-company-business-os/PROJECT.md) · [下一步](projects/P05-company-business-os/NEXT_ACTIONS.md) |
| P07 公司售后服务系统 | 离线 OTOBO 查询描述、合成响应转换、显式客户关联护栏 | [项目档案](projects/P07-after-sales-otobo/PROJECT.md) · [下一步](projects/P07-after-sales-otobo/NEXT_ACTIONS.md) |
| P08 公司内容运营 | 能碳讲座与直播的范围与待补资产档案 | [项目档案](projects/P08-company-content-operations/PROJECT.md) · [下一步](projects/P08-company-content-operations/NEXT_ACTIONS.md) |

从仓库根运行 `python -B tools/check_offline.py`。只需 Python 3.12 标准库。四组测试使用固定合成样例，覆盖 76 个用例。

[导入来源](provenance/SOURCE_HISTORY.md) 和 [逐文件清单](provenance/source-imports.json) 记录源 Git 版本、选择范围和路径调整。业务授权、数据所有者和生产来源链仍按项目分别核实。
