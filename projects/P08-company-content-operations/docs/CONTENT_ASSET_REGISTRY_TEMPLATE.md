# P08｜能碳讲座与直播内容资产登记模板草案

- 任务：P08 BACKLOG 第 1 项 / NEXT_ACTIONS（对齐公司业务线 `D5 知识运营域` 与主流程第 7 步 `归档总结`）
- project_id：P08，域 `COMPANY`（严格排除个人成长线及私人身份信息；与 P01 AI PPT 数字商品保持独立边界）
- 输入版本：company-os `02e1bbb`
- 状态：已独立复核（见 [独立复核记录](../../../docs/INDEPENDENT_REVIEW_LOG.md)），并已由离线校验器 [`registry_validator.py`](../modules/content-registry/registry_validator.py) 代码化强制；真实活动权利仍待内容权利人与业务负责人审核。
- 依据：P08 项目交接档案与全合成示例（`data_marker: COMPANY_OS_SYNTHETIC_ONLY_V0`）。本草案不代表真实历史活动已核验或已获对外发布许可。

---

## 1. 五阶段闭环流程与门禁规则（选题 → 讲义 → 直播脚本 → 审核 → 归档）

```text
[1. 选题立项] ──> [2. 讲义编制] ──> [3. 直播脚本] ──> [4. 发布前审核] ──> [5. 归档总结 (D5)]
  主题/受众/目标    大纲/图表/来源    逐字稿/互动/渠道   权利/脱敏/技术把关   版本记录/产物移交索引
```

| 阶段 | 核心产出与登记要素 | Fail-Closed 门禁规则 |
|---|---|---|
| **1. 选题立项** | 活动编号、能碳主题、目标受众、立项来源、负责角色（owner） | 未明确属于 `COMPANY` 域或混入非公司业务线路内容的选题不予立项 |
| **2. 讲义编制** | 讲义版本、章节结构、引用政策/标准出处、案例脱敏状态、素材清单 | 含真实客户名称、未授权第三方图表或生产截图的讲义不得进入代码仓 |
| **3. 直播脚本** | 直播脚本版本、时长与环节、主讲/主持角色、拟发布渠道、排期 | 未确认渠道与主讲肖像/声音许可时，全部标记为 `UNKNOWN` |
| **4. 发布前审核** | 内容权利审核人、技术合规审核人、素材许可核对结论、对外发布状态 | **只要任一素材许可、审核人或 owner 为 `UNKNOWN` / `UNVERIFIED`（或演示数据），`review_decision` 强制锁定为 `HOLD_FOR_REVIEW`，`external_publish_state` 锁定为 `BLOCKED_PENDING_RIGHTS_REVIEW`（禁止对外发布）** |
| **5. 归档总结** | 可追溯版本链、可移交产物引用、归档位置（如 D5 Wiki.js / 受控档案库） | 仅将脱敏元数据、索引与获批自有模板留存仓内；原始音视频录像与嘉宾协议留在授权业务系统 |

---

## 2. 标准资产登记表字段定义（空白模板）

在登记单场能碳讲座或直播资产时，须完整填写以下字段；任何未经核实的真实业务信息必须显式填写 `UNKNOWN` 或 `UNVERIFIED`，禁止猜测：

| 字段分类 | 字段名 | 填写要求与取值约定 | 未核实默认标记 |
|---|---|---|---|
| **基础标识** | `asset_registry_id` | 唯一登记号（合成示例用 `SYNTH-P08-...`，真实活动待 owner 制定编码规则） | — |
| | `data_marker` | 合成示例固定填 `COMPANY_OS_SYNTHETIC_ONLY_V0` | — |
| **1. 选题** | `topic_title` | 讲座/直播主题名称 | — |
| | `target_audience` | 目标受众群体（如工业企业能碳负责人、园区运营方等） | `UNKNOWN` |
| | `content_owner` | 业务负责人或负责角色（脱敏角色标识） | `UNKNOWN` |
| | `topic_source` | 选题来源（如政策解读、自有技术总结、客户共性问题脱敏提炼） | `UNKNOWN` |
| **2. 讲义** | `slides_artifact_ref` | 讲义/课件可移交产物引用（受控档案路径、文档 ID 或摘要哈希） | `UNKNOWN` |
| | `case_desensitization` | 案例脱敏状态：`SYNTHETIC_ONLY` / `DESENSITIZED_VERIFIED` / `UNVERIFIED` | `UNVERIFIED` |
| **3. 直播脚本** | `script_artifact_ref` | 直播逐字稿/主持脚本可移交产物引用 | `UNKNOWN` |
| | `planned_channels` | 拟直播/分发渠道及账号归属 | `UNKNOWN` |
| | `schedule_window` | 计划排期或举办时间窗口 | `UNKNOWN` |
| **4. 许可与审核** | `license_status` | 整体素材许可状态：`ALL_CLEARED` / `SYNTHETIC_DEMO_ONLY` / `UNVERIFIED` | `UNVERIFIED` |
| | `pre_release_reviewer` | 发布前审核人（内容权利审核 + 技术安全把关角色） | `UNKNOWN` |
| | `review_decision` | 审核结论：`APPROVED_INTERNAL` / `APPROVED_PUBLIC` / `HOLD_FOR_REVIEW` | `HOLD_FOR_REVIEW` |
| | `external_publish_state` | 对外发布状态：`NOT_PUBLISHED` / `BLOCKED_PENDING_RIGHTS_REVIEW` / `PUBLISHED` | `BLOCKED_PENDING_RIGHTS_REVIEW` |
| **5. 归档** | `current_version` | 当前版本号（对应下方版本记录表） | — |
| | `archive_index_ref` | D5 知识运营域（Wiki.js / 档案库）归档索引位置 | `UNKNOWN` |

---

## 3. 全合成示例登记单（虚构活动 `SYNTH-P08-2026-001`）

> **声明**：以下为验证登记流程闭环而构造的**全合成虚构活动**（`data_marker: COMPANY_OS_SYNTHETIC_ONLY_V0`，对应夹具 [`p08_synthetic_registry.json`](../../../tests/fixtures/content/p08_synthetic_registry.json)），不代表公司已举办该场讲座或拥有对应外部渠道。

### 3.1 主登记卡（选题 → 讲义 → 直播脚本 → 审核 → 归档）

| 字段名 | 合成示例取值 | 状态说明 |
|---|---|---|
| `asset_registry_id` | `SYNTH-P08-2026-001` | 虚构登记单号 |
| `data_marker` | `COMPANY_OS_SYNTHETIC_ONLY_V0` | 仅限仓内离线流程验证 |
| `topic_title` | 《工业园区能碳监测与配额盘查实务（虚构示例讲座）》 | 第 1 阶段：选题立项 |
| `target_audience` | 制造业厂务与园区能碳管理岗位（合成受众画像） | 第 1 阶段：选题立项 |
| `content_owner` | `UNKNOWN`（待指定内容运营负责人；协同角色 `Project Agent` / `Technical Agent`） | 真实 owner 未核实 |
| `topic_source` | 内部合成示例选题（基于公开能碳通识框架虚构，不含真实客户项目资料） | 来源明确为合成 |
| `slides_artifact_ref` | `synthetic://p08/2026/SYNTH-P08-2026-001/slides_outline_v0.2.md` | 第 2 阶段：讲义可移交引用 |
| `case_desensitization` | `SYNTHETIC_ONLY`（示例内能耗曲线与园区名称全部虚构，无真实企业数据） | 脱敏状态已明确 |
| `script_artifact_ref` | `synthetic://p08/2026/SYNTH-P08-2026-001/live_script_v0.2.md` | 第 3 阶段：直播脚本可移交引用 |
| `planned_channels` | `UNKNOWN`（目标直播平台、企业账号与推流权限待确认） | 真实渠道未核实 |
| `schedule_window` | `UNKNOWN`（虚构排期基准日 `2026-11-20`，非真实排期） | 真实排期未核实 |
| `license_status` | `SYNTHETIC_DEMO_ONLY`（引用的外部行业标准图例与嘉宾肖像授权均为 `UNKNOWN`） | 第 4 阶段：见 3.3 素材许可表 |
| `pre_release_reviewer` | 内容权利审核人：`UNKNOWN`；技术把关角色：`Technical Agent`（待授权确认） | 第 4 阶段：发布前审核人 |
| `review_decision` | `HOLD_FOR_REVIEW`（因真实 owner、发布渠道与第三方素材许可均为 `UNKNOWN`，拦截外发） | 触发门禁规则 |
| `external_publish_state` | `BLOCKED_PENDING_RIGHTS_REVIEW`（严禁对外发布，仅作内部模板演示） | 第 4 阶段：对外发布状态 |
| `current_version` | `v0.3-synth` | 第 5 阶段：见 3.2 版本记录 |
| `archive_index_ref` | `UNKNOWN`（目标归入 `D5 知识运营域` Wiki.js 讲座归档区，生产路径待确认） | 第 5 阶段：归档索引 |

### 3.2 可追溯版本记录表（Version History）

| 版本号 | 日期 | 操作角色 | 阶段 | 输入引用 | 可移交产物引用 | 变更摘要与审核状态 |
|---|---|---|---|---|---|---|
| `v0.1-synth` | 2026-11-10 | 内容规划 Agent | 1. 选题 | 合成能碳主题提纲 | `synthetic://p08/2026/SYNTH-P08-2026-001/topic_brief_v0.1.md` | 建立虚构讲座选题、受众定义与合规边界声明 |
| `v0.2-synth` | 2026-11-14 | 内容编写 Agent | 2. 讲义<br>3. 脚本 | `topic_brief_v0.1.md` | `synthetic://p08/2026/SYNTH-P08-2026-001/slides_outline_v0.2.md`<br>`synthetic://p08/2026/SYNTH-P08-2026-001/live_script_v0.2.md` | 完成 45 分钟合成讲义提纲与直播串词脚本；所有企业算例均使用虚构参数 |
| `v0.3-synth` | 2026-11-17 | 审核/归档 Agent | 4. 审核<br>5. 归档 | `slides_outline_v0.2.md`<br>`live_script_v0.2.md` | `projects/P08-company-content-operations/docs/CONTENT_ASSET_REGISTRY_TEMPLATE.md` | 核对素材许可与发布前审核项；因真实 owner/渠道/外部许可为 `UNKNOWN`，锁定为 `BLOCKED_PENDING_RIGHTS_REVIEW` 并生成移交登记单 |

### 3.3 素材许可与权利边界明细表（Asset License Breakdown）

| 素材项编号 | 素材类型 | 所属阶段 | 来源说明 | 许可状态 | 对外发布可用性 | 备注 |
|---|---|---|---|---|---|---|
| `MAT-01` | 讲义正文与直播串词框架 | 讲义 / 脚本 | 仓内合成编写（`COMPANY_OS_SYNTHETIC_ONLY_V0`） | `SYNTHETIC_DEMO_ONLY` | 否（仅内部模板） | 不含真实客户或生产商业秘密 |
| `MAT-02` | 虚构园区能耗核算算例表 | 讲义 | 人工构造的合成数值 | `SYNTHETIC_DEMO_ONLY` | 否（仅内部模板） | 若替换为真实客户案例，必须取得客户书面脱敏授权 |
| `MAT-03` | 第三方行业报告配图/字体 | 讲义 | `UNKNOWN` | `UNKNOWN` | **禁止外发** | 须由内容权利人逐项核实商用直播与回放许可 |
| `MAT-04` | 主讲人/嘉宾肖像、声音与录播文件 | 直播 / 归档 | `UNKNOWN`（留在授权业务系统，不入代码仓） | `UNKNOWN` | **禁止外发** | 涉及自然人权利，须单独签署授权并保存在受控档案系统 |

---

## 4. 待内容权利人与业务 Owner 确认事项

1. **历史活动与存量素材盘点（对应 P08 BACKLOG 第 2 项）**：由权利人指定受控目录或批准的内容索引，按本模板逐项补录历史讲义、脚本、录播的来源与许可状态。
2. **审核责任人与发布渠道确认**：明确能碳讲座/直播的实际业务 owner、内容权利审核人、目标直播渠道及归档至 `D5 知识运营域`（Wiki.js / 档案库）的正式路径。
3. **自有内容工具边界评估（对应 P08 BACKLOG 第 3 项）**：确认是否存在讲座/直播辅助工具源码，核实其版本及与 P01 AI PPT 数字商品、公司内部知识库的隔离边界。
