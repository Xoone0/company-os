# P07 · 公司售后服务系统｜OTOBO 工单与 SLA

**使命与建设原因**　让工单查询、客户关联、跟进状态和时限规则可以解释并审核，避免把合成字段误用于实际客户。

**业务目标**　作为顶层 [`C-TICKET-001`](../../contracts/C-TICKET-001.md) 契约提供方（对应 [顶层架构](../../docs/ARCHITECTURE.md) `D4 技术服务域` 与第 6 步「售后维护」），通过公司自有适配器描述工单查询和详情请求、规范化已验证响应，对未明确关联的对象进入人工复核。正式 SLA 状态机、计时口径、升级与责任人 UNKNOWN，须按 [生产就绪清单](../../docs/PRODUCTION_READINESS.md) 清单 B 由售后负责人确认。

**技术架构与来源**　当前可开发范围为 `modules/otobo-adapter/otobo_adapter.py`，Python 标准库，使用显式契约、前导 `"/"` 路径校验、URL 百分号编码、受控 ISO 时间戳归一化开关及标记的合成响应。源码源于 R1 `f467f9a17ef2ca1fdba8d3ddb9b33fdb68f59ae3`。NAS Web/daemon/DB/Redis/Elasticsearch 容器及当前配置、镜像与源码对应关系 UNKNOWN。owner UNKNOWN。

[当前状态](CURRENT_STATE.md) · [Backlog](BACKLOG.md) · [下一步](NEXT_ACTIONS.md) · [开发指令](CLAUDE.md) · [C-TICKET-001 契约](../../contracts/C-TICKET-001.md) · [生产就绪清单](../../docs/PRODUCTION_READINESS.md)
