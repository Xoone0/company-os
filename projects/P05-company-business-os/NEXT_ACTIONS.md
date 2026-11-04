# P05 下一项工作

先从仓库根运行 `python -B tools/check_offline.py`，记录输入 SHA 和 P05 三组测试结果。下一项可执行任务是对 `adapters/crm_adapter.py`、`adapters/compat_bridge.py` 与 `compatibility/` 的合成数据流制作字段责任表，区分“源 schema 约束”“离线兼容推导”“待 owner 确认”。验收时每行应能定位到现有断言，遇到无法核验的生产含义写 UNKNOWN。

产物留在本项目 docs，交给熟悉契约的另一 Agent 复核。部署与持久化信息在资料权利人提供授权摘要后补录。
