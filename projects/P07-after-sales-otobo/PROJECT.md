# P07 · 公司售后服务系统｜OTOBO 工单与 SLA

**使命与建设原因**　让工单查询、客户关联、跟进状态和时限规则可以解释并审核，避免把合成字段误用于实际客户。

**业务目标**　通过公司自有适配器描述工单查询和读取请求，规范化已验证响应，对未明确关联的对象进入人工复核。正式 SLA 状态机、计时口径、升级与责任人 UNKNOWN，须由售后负责人确认。

**技术架构与来源**　当前可开发范围为 `modules/otobo-adapter/otobo_adapter.py`，Python 标准库，使用显式契约和标记的合成响应。源码源于 R1 `f467f9a17ef2ca1fdba8d3ddb9b33fdb68f59ae3`。历史上位于 P05 离线恢复目录，现作为 P07 自有适配器单一落点。NAS Web/daemon/DB/Redis/Elasticsearch 容器及当前配置、镜像与源码对应关系 UNKNOWN。owner UNKNOWN。

[当前状态](CURRENT_STATE.md) · [Backlog](BACKLOG.md) · [下一步](NEXT_ACTIONS.md) · [开发指令](CLAUDE.md)
