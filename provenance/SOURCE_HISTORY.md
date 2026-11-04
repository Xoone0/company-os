# 离线源码来源与历史

- R1 是既有 Company OS 离线恢复 Git 仓库。读取基线 `f467f9a17ef2ca1fdba8d3ddb9b33fdb68f59ae3`。本地原仓保存完整对象与 17 个可达提交。source-imports.json 保留这 17 个提交的 SHA、父提交和日期，及入选文件的源 blob、原字节和导入字节 SHA-256。新公司仓的 Git 历史从本次精选导入开始。
- R2 是已提取离线准备包里的 source_snapshot，包含 company_maintenance_followup_v0 与 company_maintenance_offline_compat_v0_1。本次按单文件 SHA-256 追溯，权威生产 revision 为 UNKNOWN。
- P05 接收 CRM、transport、mapping、bridge、兼容层和维保引擎。P07 单独维护 OTOBO 适配器。测试拆分保留原 22 个适配器测试的断言，第 22 项字段守卫跟随 P05 mapping。桥接测试改为仓内相对位置。两个项目共用仓内 tests/fixtures/maintenance 下四份明确标记合成的样例。
- 迁移检查覆盖每个入选脚本/JSON 的凭据格式、凭据字面量、局域网/本机路径、电话/邮箱模式。逐项核对合成固定标签、虚构标识及测试用途。生产配置、客户清单原件、内部知识全文、部署探测脚本、运行日志、截图、压缩包和证据导出留在原环境。v0.1 的 12 项字段审计测试依赖历史契约摘录/映射证据，当前导入不包含该证据包。
- Company Hermes 技能快照与 allowed_facts/conflicts 知识文件、多个修订版耦合，权利与审批版本待核。Wiki.js 自有扩展、CordysCRM/OTOBO 当前生产契约与具体容器/镜像版本 UNKNOWN。
- 真实 SOURCE → BUILD → IMAGE → CONTAINER 关系待生产元数据补审。导入的离线模块可独立开发。
