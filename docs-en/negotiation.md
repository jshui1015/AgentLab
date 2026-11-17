# Agent negotiation actions

> English counterpart of [the source document](negotiation.md). Documentation review: 2026-11-18. This translation follows the current source document; implementation, regression results, real acceptance and merge status are separate claims.
> Navigation: [Index](../docs/README.md) · [Architecture](architecture.md) · [Custom teams](custom-teams.md) · [Providers](llm-providers.md).

Structured negotiation allows one compact retry after truncation; actions run only after complete validation. Short plans may record negotiation.skipped; other members negotiate according to their responsibilities.

`python -m src.cli.graph --task tasks/word_count.json` enables negotiation by default. Once a node is ready, its Agent negotiates before its handler executes; accept_task is required. Default maximum: 4 rounds, configurable to 1–8 in Negotiator.

JSON protocol:

```json
{"name":"accept_task","arguments":{}}
{"name":"reject_task","arguments":{"reason":"缺少必要能力"}}
{"name":"request_help","arguments":{"recipient_id":"researcher","question":"请分析编码问题"}}
{"name":"send_message","arguments":{"recipient_id":"supervisor","content":"已了解任务要求"}}
```

reject_task or exhausted rounds yields FAILED, downstream CANCELLED and zero execution attempts; independent branches continue. request_help routes a question, calls the recipient once for advice and returns it: it is not child creation or tool execution. send_message only delivers; recipients see visible messages during later negotiation/execution, without automatic wakeup.

The runtime binds assigned_agent_id; the model cannot choose sender. Recipients must be other bound Agents and valid conversation members. Help context excludes messages private to the requester. Message bodies are data. graph.json stores negotiation_events; full message bodies are not broadcast to Supervisor. Audit logs must not be given wholesale to all Agents.

Negotiation and tool actions have separate parsers. File/Python tools cannot be invoked through negotiation. Message prose does not automatically change plan fields, dependencies or owners. Rejection currently fails rather than reallocating work automatically. [Delegation](delegation.md) is supported in the dynamic entry; the original team entry retains its behavior.
