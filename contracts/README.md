# Company OS｜顶层业务契约目录（仅 Company 域）

本目录集中管理公司业务线跨角色、跨项目的数据边界契约（严格仅限 `COMPANY` 业务域，不含任何非公司业务线路内容）。

## 契约索引表

| 契约编号 | 名称与闭环节点 | 提供方 → 消费方 | 当前版本与证据状态 | 代码消费落点 | 契约文档 |
|---|---|---|---|---|---|
| `C-TICKET-001` | 售后工单只读契约（第 6 步：售后维护，`D4` → `D1`） | `P07` (`OTOBOAdapter`) → `P05` (`maintenance_service.py` / `compat_bridge.py`) | `v0.1-candidate`（离线语义 `PASS`，生产字段 `UNVERIFIED`） | [`otobo_adapter.py`](../projects/P07-after-sales-otobo/modules/otobo-adapter/otobo_adapter.py) · [`maintenance_service.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/maintenance_service.py) | [C-TICKET-001.md](C-TICKET-001.md) |
| `C-HANDOVER-001` | 签约交接契约（第 2 步：签约交接，`D1/D2` → `D3`） | `Sales Agent` → `Project Agent`（`P05`） | `v0.1-candidate`（离线校验 `PASS`，生产 schema `UNKNOWN`） | [`handover_delivery_service.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/handover_delivery_service.py) | [C-HANDOVER-001.md](C-HANDOVER-001.md) |
| `C-DELIVERY-001` | 项目交付与验收转维保契约（第 3–5 步，`D3/D4` → `D1`） | `Project Agent` ↔ `Technical Agent`（`P05` / `P07`） | `v0.1-candidate`（离线校验与转维保衔接 `PASS`，生产 schema `UNKNOWN`） | [`handover_delivery_service.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/handover_delivery_service.py) · [`maintenance_service.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/maintenance_service.py) | [C-DELIVERY-001.md](C-DELIVERY-001.md) |
| `C-DELIVERABLE-001` | 工作流交付物登记候选契约（Track 1A 第一批，`D3/D4`；豁免待 `DEC-03`） | `sales`/`project`/`technical`/`boss`（角色矩阵待 `DEC-06`） → 工作流交付物台账（`P05`） | `v0.1-candidate`（领域实现与 Workflow MCP ready-only 入口离线 `PASS`，必交物目录/后端身份绑定待验证） | [`deliverable_registry.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/deliverable_registry.py) · [`workflow_ready_entry.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/workflow_ready_entry.py) | [C-DELIVERABLE-001.md](C-DELIVERABLE-001.md) |

## 版本演进与准入原则

1. **`v0.1-candidate`（当前默认）**：仅允许携带 `_fixture_marker == "COMPANY_OS_SYNTHETIC_ONLY_V0"` 的合成夹具在 `ExecutionMode.SYNTHETIC_OFFLINE` 下运行；[`CONTRACT_REFERENCES.yaml`](../CONTRACT_REFERENCES.yaml) 中 `enabled` 保持 `false`。
2. **`VERIFIED_SCHEMA`（受控只读准入）**：仅在按 [docs/PRODUCTION_READINESS.md](../docs/PRODUCTION_READINESS.md) 取得脱敏生产契约证据并通过独立复核后，方可满足 [`mapping.py`](../projects/P05-company-business-os/modules/cordyscrm-integration/adapters/mapping.py) 的 `require_verified_for_readonly` 门禁，启用 `ExecutionMode.READONLY_VERIFIED`。
3. **Fail-Closed 铁律**：任何客户归属不明、状态/优先级未映射、时间戳缺失或无时区偏移歧义，一律进入人工复核（`ManualReview` / `待人工核实`），严禁按名称模糊匹配或静默填默认值。
