# Agent协商动作

> 文档核对：2026-11-17。协商支持结构化动作和一次截断精简重试，通过完整动作校验后才执行。短计划可以记录 negotiation.skipped；其他角色按成员职责协商。
> 导航：[文档索引](README.md) · [当前架构](architecture.md) · [自定义团队](custom-teams.md) · [模型切换](llm-providers.md)。

动态入口 `python -m src.cli.graph --task tasks/word_count.json` 默认开启协商。子任务就绪后，负责Agent先协商，accept_task后才调用执行处理器。每项默认最多4轮（可通过Negotiator构造参数配置1至8）。

JSON协议：

```json
{"name":"accept_task","arguments":{}}
{"name":"reject_task","arguments":{"reason":"缺少必要能力"}}
{"name":"request_help","arguments":{"recipient_id":"researcher","question":"请分析编码问题"}}
{"name":"send_message","arguments":{"recipient_id":"supervisor","content":"已了解任务要求"}}
```

reject_task或耗尽轮次将本节点FAILED，下游CANCELLED，执行次数保持0；独立分支仍继续。request_help经消息路由发送，调用被请求Agent生成一次建议，再回传原Agent；不是创建子任务或执行工具。send_message仅投递，不自动唤醒接收者；接收者以后协商或执行时才看到可见消息。

身份由运行时从assigned_agent_id绑定，模型不可指定sender。接收者必须是其他已绑定Agent且通过会话成员校验。帮助上下文不会包含只发给请求者的私密消息。正文作为数据处理。graph.json记录negotiation_events，不把全部消息正文广播给Supervisor；日志是运行时审计文件，不应直接交给所有Agent。

协商协议与现有工具动作分开解析，不允许通过协商通道调用文件或Python工具。计划字段、依赖和负责人不会因消息正文自动改变。当前拒绝直接失败，未实现自动重新分配；主动委派已接入动态入口，见 [委派说明](delegation.md)。原team入口保持原行为。
