# 一次性、限范围权限申请

> 文档核对：2026-11-17。权限申请只授权原身份、轮次、阶段和具体 URL 的一次操作，不修改长期 allowed_tools；禁止目标不能通过批准绕过。
> 导航：[文档索引](README.md) · [当前架构](architecture.md) · [自定义团队](custom-teams.md) · [模型切换](llm-providers.md)。

首版将任务中的 `fetch_url` 分成默认允许、可申请和禁止三类。复用现有 `WAITING_APPROVAL → approve/reject → resume`，无需新 CLI 命令或模型动作。一次批准只允许原 Agent 在原任务、子任务、执行轮次和阶段执行当前动作，不修改 AgentProfile 或 allowed_tools。

## 任务配置

任务 JSON 可选增加：

```json
"permission_policy": {
  "fetch_url": {
    "requestable_domains": ["docs.python.org"],
    "reason": "核对官方文档，网页正文逐次批准"
  }
}
```

这份策略属于用户提供、程序校验并保存到检查点的任务配置，不由 Agent 的动作或网页内容决定。恢复使用本次运行保存的策略；编辑原任务 JSON 不会改变已启动任务。

配置后，该任务 Coder 的默认工具列表移除 fetch_url，web_search 等现有工具保留。Coder 发出普通 fetch_url 时，运行时仅允许针对列明的公开域名申请单次权限。域名按精确主机匹配，不隐含允许子域名，不接受 IP、通配符、协议、端口或路径。仅支持 HTTP/HTTPS 默认端口。没有配置策略的任务保留原联网行为。

| 分类 | 处理 |
| --- | --- |
| 默认允许 | 检查原有工具权限，随后继续敏感动作审批策略 |
| 可申请 | 仅本任务、Coder、coder 阶段及指定公开域名的 fetch_url；创建单次审批 |
| 禁止 | 其他角色/任务/阶段、非指定域名、内网、凭据 URL、越界路径、未开放的其他权限；直接拒绝 |

未提供关闭隔离、读取凭据、访问内网等可申请权限。批准不能突破这些硬限制。

## 批准的具体范围

`permission_binding` 由执行器生成，绑定 task_id、subtask_id、agent_id、attempt、阶段、工作区、工具名、规范化 URL、实际 max_chars、申请原因、任务可申请域名清单，以及 `uses=1`、`redirect_scope=exact-url`。具体 URL 包括路径和查询串；批准不意味着允许持续访问整个域名。

execute_action 与 request_approval 共用参数、硬限制和权限判断。变更目标、参数、轮次、阶段或策略后，旧批准失效。目标仍可申请时沿用工具循环创建新请求；目标已禁止时直接返回失败结果给 Agent，不再创建权限申请。同一动作若同时有敏感审批规则，单个请求同时带 runtime_binding 和 permission_binding，两者均须匹配。

批准后复用现有执行记录消费这次权限。重复使用同一 request_id 返回原结果，不再次抓取；新的动作即使 URL 相同，也必须重新申请。RUNNING 记录转 UNKNOWN 并停止，不自动重放。拒绝原因作为工具结果交回原 Coder，可以改用之前的搜索摘要。未回复时多次恢复仍等待同一请求，不增加步骤、工具调用或执行轮次。

## 网络硬限制

审批前及恢复时检查 DNS。实际抓取使用受限传输，禁用环境代理，对最终连接时的 DNS 结果逐一校验，仅连接已验证的公开地址，保持原主机的 HTTP Host 与 TLS SNI/证书校验，避免检查后再次解析造成 DNS 重绑定。该路径不接受 fake-IP 放行。

每次重定向先校验规范化的 URL 与批准目标完全相同，路径、查询串、域名、协议变化均拦截。内网、其他域名、同域其他页面不会收到重定向请求；需要抓取另一个公开 URL 时，应由 Agent 发出新的动作并重新申请。依赖企业代理或 fake-IP DNS 的网络可能无法使用受限抓取，不能以放宽这些检查作为恢复手段。其他任务的原网络路径保持不变。

## CLI 演示

```bash
python -m src.cli.app run --task tasks/restricted_fetch.json --max-revisions 0
python -m src.cli.app requests --run-id <运行ID>
python -m src.cli.app approve --run-id <运行ID> --request-id <请求ID>
# 或 reject --run-id <运行ID> --request-id <请求ID> --reason "请使用搜索摘要"
python -m src.cli.app resume --run-id <运行ID>
```

requests 展示 Agent、工具、目标 URL、原因、任务、子任务、轮次、阶段和仅当前动作一次的有效范围。approve/reject 只保存决定；resume 才执行。

## 验收

```bash
python scripts/permission_acceptance.py
python -m unittest tests.test_permission_policy -v
python -m unittest discover -s tests -v
```

本次专项按要求使用可控模型和假的网络工具记录次数，CLI、Graph、SQLite、执行器与跨进程恢复均为真实实现；不将该结果记为真实 HKGAI 或外网抓取实测。证据见 [one-action-permissions.json](evidence/one-action-permissions.json)。

跨进程覆盖批准后抓取一次、拒绝后零抓取并转搜索摘要、改变 URL 后新申请、轮次篡改被续执行身份检查拒绝、策略撤销、内网目标零申请，以及内网/同域跨路径重定向拦截。完成后再次恢复不新增抓取且保持终态耗时。单元测试另覆盖新轮次申请、参数/身份/阶段变化、长期权限不变、同 URL 新动作仍需申请、UNKNOWN、DNS 重绑定、代理禁用和双重审批约束。

本轮结果：专项 10 项测试通过，包含 8 组跨进程场景；最终全量 291 项测试通过。逐请求执行记录已核对：拒绝、策略撤销和过期旧批准均无执行记录，获批新动作只有一条记录；重定向越界记录为失败，禁止目标未收到请求。
