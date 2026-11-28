# P05 下一项工作

PR #14 资产已通过独立逐行复核（见 [docs/INDEPENDENT_REVIEW_LOG.md](../../docs/INDEPENDENT_REVIEW_LOG.md)），D2/D3 契约离线校验与转维保衔接（`handover_delivery_service.py`）、`CordysCRMAdapter.get_customer` 详情闭环及全仓离线 CI 守卫已完成落地（全仓六组 `172` 项测试通过）。下一项可执行任务按顺序：

1. 对本轮新增的 `handover_delivery_service.py`（`HD#01–07`）、`get_customer`（`CRM#47`）及全仓守卫（`RG#01–04`）执行增量独立复核。
2. 由业务 Owner 按 [docs/PRODUCTION_READINESS.md](../../docs/PRODUCTION_READINESS.md) 清单 A 与清单 D 回填脱敏生产证据与决策（覆盖真实 CRM 分页上限、生产时间戳标准时区、客户详情扩展字段、权威 `Crosswalk` 维护机制、D2/D3 真实源系统及 NAS 来源链）。
3. 待清单 A、B、D 全部达成 `PASS` 后，在受控沙箱执行 `ExecutionMode.READONLY_VERIFIED` 联调验收。

部署与持久化信息在资料权利人提供授权摘要后补录。
