# Company OS 接棒

1. 先读 README.md，根据任务定位 Project ID，再读该目录的 PROJECT.md、CURRENT_STATE.md、BACKLOG.md、NEXT_ACTIONS.md 和 CLAUDE.md。
2. 依据任务能力选择规划、执行、复核者。Claude Code、Codex、GPT、Hermes、Research、Design 及后续 Agent 可承担相应角色。身份和角色不授予数据访问权。
3. 开始修改前记录输入提交与任务范围。仅使用 Company 域授权资料、合成样例和本项目允许的路径。生产数据库、真实工单/客户、Hermes 会话、私人资料和秘密不属于代码仓。
4. 修改后记录测试命令、结果、未解问题、后继任务及产物提交。高风险生产动作、跨域资料和客户内容由相应权利人/用户单独授权。
5. 按 [导入来源](provenance/SOURCE_HISTORY.md) 判断历史结论；以当前根运行 `python -B tools/check_offline.py` 可重现离线功能。禁止用离线通过结果推导 NAS 部署、CRM/OTOBO 真实接口或 SLA 已上线。
