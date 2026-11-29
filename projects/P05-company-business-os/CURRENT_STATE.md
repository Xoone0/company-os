# P05 当前状态

| 状态 | 范围与证据 |
|---|---|
| PASS | 本次独立离线运行 CRM 适配/领域服务/D2-D3 契约/审批守卫/交付物登记 `119` 项、兼容层黄金基准 `33` 项、维保跟进黄金基准 `26` 项，共 `178` 项（全仓六组共 `219` 项）。参见仓库根验证入口。 |
| CLOSED | 本轮精选离线源码与合成测试的本地整理；来源和改动位置已入逐文件清单。 |
| PASS | 2026-11-04 至 2026-11-17 完成 [字段责任表](docs/FIELD_RESPONSIBILITY.md)、第 9 节失败路径单测、发现 1–2 离线修复及独立复核（输入 `cdbe079` → `02e1bbb`）。 |
| PASS | 2026-11-27 由 Antigravity 在输入 `149ab84` 上完成顶层架构与契约收拢（PR #14，`6a131a9`）、`maintenance_service.py` 领域编排服务、双轨模式门禁与适配器边界修复；随后由独立只读 Subagent 在输入 `6a131a9` 上逐行复核全部通过（见 [独立复核记录](../../docs/INDEPENDENT_REVIEW_LOG.md)）。 |
| PASS | 2026-11-28 由 Antigravity 在输入 `6a131a9` 上落地 D2/D3 离线契约校验与转维保衔接（`handover_delivery_service.py`）、`CordysCRMAdapter.get_customer` 详情读取闭环与全仓离线 CI 守卫（PR #15，`a33d2b1`）。 |
| PASS | 2026-11-28 基于 FNOS 只读复测（`ed3fb2a`）完成 [FNOS 现场整改与演进规划](../../docs/FNOS_REMEDIATION_PLAN.md)（Phase 0–3）并响应 PR #17 复核意见收紧边界：`handover_delivery_service.py` 强制历史豁免核验 `created_on` 与 `legacy_cutover_date`、转正式维保独立核验 `contract_status == "signed"`、旁路巡检按严格规则审计（`HD#08–11`）；`approval_guard.py` 强制 `update` 绑定目标客户 `id`、区分缺省字段与显式 `null` 清空、要求 `create` 基于完整 `CustomerPage` 查重（`AG#01–07`），已合入 `ops/fnos-field-feedback`（`7f75de0`）。 |
| PASS | 2026-11-28 基于 `ops/fnos-field-feedback`（`87001ac`，含 Codex Track 0B 验收 PR #18）完成 [Hermes 插件来源收敛与 Track 1A 阻塞报告](../../docs/HERMES_PLUGIN_SOURCE_CONVERGENCE.md)、零泄漏差异清单工具 `tools/plugin_drift_manifest.py`（`PDM#01–11`，含扫描前根目录与解析目标校验、敏感目录剪枝与敏感/非 `.py` 软链拦截），以及 Track 1A 交付物登记候选契约 [`C-DELIVERABLE-001`](../../contracts/C-DELIVERABLE-001.md) 与离线实现 `deliverable_registry.py`（响应 PR #19 多轮复核：收紧 `fullmatch()`、离线拒绝已确认角色策略、服务端固定 `status="ready"` 拒收 `status="waived"`、服务端已验证调用者身份与显式 `null` 校验、拒收请求先写审计再退出，`DR#01–25`）。`python -B tools/check_offline.py` 六组共 `219` 项全部通过。 |
| OPEN | 真实 CRM 分页上限、生产时间戳时区、客户详情扩展字段、Company Hermes、D2/D3 真实源系统归属、Track 1A 独立 `ready` 登记入口（既有 `wf_deliverable_add` 混用 `waived` 禁止直放）、各阶段必交物目录与角色矩阵（`DEC-06`）和 Wiki.js 自有扩展待按 [顶层生产就绪清单](../../docs/PRODUCTION_READINESS.md) 与 [Hermes 收敛报告](../../docs/HERMES_PLUGIN_SOURCE_CONVERGENCE.md) 确认。 |
| BLOCKED | 当前 `companyos-integration` 权威源码与 3 份差异文件裁决、Track 1A 独立登记入口服务端改造、CRM/OTOBO 生产契约与 NAS 构建/镜像/容器来源链尚未完成核验；仓库默认锁定 `SYNTHETIC_OFFLINE` 与 `OfflineTransport`。 |

历史决定包括使用显式 `Crosswalk`，缺失对应关系进入人工复核；自有 OTOBO 适配器单一落点为 P07；严格保持仅 Company 业务单线。
