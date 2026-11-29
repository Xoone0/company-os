# FNOS Hermes `companyos-integration` 源码基线

2026-11-29 从 FNOS 当前加载的 v0.1.0 插件提取了 16 个 Python 文件和 `plugin.yaml`。以加载副本作为行为回归基线。加载副本无 Git 工作树，归档中的文件与取证文件逐字节一致。镜像 ID、输入提交和逐文件 SHA-256 见 [来源清单](source-baseline.json)。归档范围仅含插件代码、插件声明和合成回归。运行配置、角色分配、凭据和业务审计文件留在 FNOS。

## 隔离核验

在 FNOS 用现网同一 Hermes 镜像启动临时容器。关闭外网，使用只读源码挂载、合成身份与配置，以及临时状态和本地模拟后端。

- 工作区原有集成套件在替换演示身份、使用合成策略及临时文件路径后，68 项检查通过。
- 仓内 4 项专项回归核验了按配置构造 Cordys 客户详情路径、联系人更新前读取并保留字段、状态及审计核验关联请求 ID，以及审计记录修改和尾部截断检测。
- 现场配置确认 `customer.get` 实际使用 `GET /account/get/{id}`。该覆盖来自现场配置。默认适配器回退路径不代表现场使用的路由。

用下列命令重跑仓内专项回归。当前目录应为本目录，镜像为 [来源清单](source-baseline.json) 记录的本地 Hermes 镜像 ID。

```bash
docker run --rm --pull=never --network none --read-only \
  --user 65534:65534 --cap-drop ALL --security-opt no-new-privileges \
  --tmpfs /tmp:rw,nosuid,nodev,size=32m \
  -e HOME=/tmp -e PYTHONPATH=/opt/hermes \
  --mount "type=bind,src=$PWD,dst=/review,readonly" -w /review \
  --entrypoint python3 sha256:4d2f4130af5e720f19f1e420c1f474fce4aadc164ff95be85d8cdfdc110e9946 \
  -B -m unittest discover -s tests -p test_loaded_baseline.py -v
```

## 独立复核关注点

- [CordysCRMAdapter](../../../projects/P05-company-business-os/modules/cordyscrm-integration/adapters/crm_adapter.py) 是离线参考契约。归档的是 Hermes 当前加载代码，其 Cordys 适配器保留现网配置覆盖与写入行为。
- [审批守卫](../../../projects/P05-company-business-os/modules/cordyscrm-integration/approval_guard.py) 的完整查重与目标 ID 契约应在后续独立变更对齐。隔离套件验证了旧插件的审批载荷一致性、会话绑定和禁止重放。
- 合成复测确认，有审计头文件但整个日志正文缺失时，直接调用 `AuditLog.verify()` 仍返回 `empty`。这是加载副本的待修边界。现有状态和审计工具会先追加自身的审计事件。
- 本次归档不构成现场部署。以 [Phase 2 核查报告](../../../docs/HERMES_PLUGIN_SOURCE_CONVERGENCE.md) 作为后续部署来源链入口。
