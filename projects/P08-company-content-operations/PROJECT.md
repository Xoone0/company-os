# P08 · 公司内容运营｜能碳讲座与直播

**使命与建设原因**　让公司围绕能碳主题的讲座和直播可规划、可复用、可追溯，明确内容来源和发布许可。

**业务目标**　维护选题、讲义/直播脚本、活动排期、发布审核及归档索引（对齐 [顶层系统架构](../../docs/ARCHITECTURE.md) `D5 知识运营域` 与第 7 步「归档总结」）。目标渠道、负责人、KPI、活动形式与工具技术栈 UNKNOWN。

**资产与架构**　包含五阶段登记模板 [CONTENT_ASSET_REGISTRY_TEMPLATE.md](docs/CONTENT_ASSET_REGISTRY_TEMPLATE.md) 与离线门禁校验模块 `modules/content-registry/registry_validator.py`（Python 标准库，强制 `COMPANY` 单线域隔离、版本链追溯及未清权锁定 `HOLD_FOR_REVIEW` / `BLOCKED_PENDING_RIGHTS_REVIEW`）。专属工具源码、已发布素材、部署位置和源码版本 UNKNOWN。P01 的 AI PPT 数字商品、公司内部知识库均有独立边界。owner UNKNOWN。

[当前状态](CURRENT_STATE.md) · [Backlog](BACKLOG.md) · [下一步](NEXT_ACTIONS.md) · [开发指令](CLAUDE.md) · [登记模板](docs/CONTENT_ASSET_REGISTRY_TEMPLATE.md) · [生产就绪清单](../../docs/PRODUCTION_READINESS.md)
