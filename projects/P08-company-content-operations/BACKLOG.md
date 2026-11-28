# P08 Backlog

| 顺序 | 状态 | 任务 | 验收条件 |
|---|---|---|---|
| 1 | DONE（company-os#9；已独立复核） | 编制讲座/直播资产登记模板 | 包含主题、受众、owner、来源、许可、审核、版本及对外发布状态；已由独立 Subagent 复核通过。见 [docs/CONTENT_ASSET_REGISTRY_TEMPLATE.md](docs/CONTENT_ASSET_REGISTRY_TEMPLATE.md) |
| 1a | DONE（待独立复核） | 将五阶段登记字段与发布前锁止门禁编码为离线校验模块 | 新增 `modules/content-registry/registry_validator.py` 与 `5` 项合成单测接入 `tools/check_offline.py` |
| 2 | BLOCKED | 核对已有讲义、脚本与活动 | 权利人按 [docs/PRODUCTION_READINESS.md](../../docs/PRODUCTION_READINESS.md) 清单 C 指出具体目录或批准的内容索引，逐项记录许可 |
| 3 | BLOCKED | 评估可复用自有工具 | 得到来源与版本，明确输入/输出和脱敏验收样例 |
