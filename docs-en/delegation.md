# Proactive child-task creation and delegation

> English counterpart of [the source document](delegation.md). Documentation review: 2026-11-18. This translation follows the current source document; implementation, regression results, real acceptance and merge status are separate claims.
> Navigation: [Index](../docs/README.md) · [Architecture](architecture.md) · [Custom teams](custom-teams.md) · [Providers](llm-providers.md).

Delegation shares the scheduler, budgets and checkpoint machinery. Member IDs and execution roles are distinct; multiple coders need not all receive nodes.

The dynamic entry supports this negotiation action:

```json
{"name":"delegate_task","arguments":{"goal":"分析输入文本格式，给出处理建议","capability":"researcher","acceptance_criteria":["明确格式","给出处理建议"]}}
```

Run `python -m src.cli.graph --task tasks/word_count.json`. Real model requests consume quota. The model delegates only when needed; no run is guaranteed to emit the action.

The scheduler selects another capable Agent with a handler, creates a UUID child bound to the same task_id and parent_subtask_id, and increments depth. Models cannot choose identity, state or dependencies. The parent enters WAITING_DEPENDENCY. The child negotiates and executes independently; completion returns the parent to READY with the result in its next original negotiation round. Completed children and parent negotiations are not restarted unnecessarily.

The documented nested delegation is synchronous waiting, not an independently resumable child pause. Children inherit completed prerequisites, not a dependency on their parent, avoiding cycles. Parents explicitly receive child results; delegated_results recursively carries evidence to the final Verifier through normal graph dependencies.

Budgets: at most 8 total initial/dynamic tasks, depth 2, 2 children per parent and 4 negotiation rounds per node, configured in GraphScheduler/Negotiator. Budget exhaustion, unknown capability or no other available Agent returns an error; the parent may accept/reject within remaining rounds. Every delegate_task consumes a negotiation round, even if denied.

Child rejection/failure returns to the parent for further decisions. A failed child still counts as graph failure and is not hidden by parent success. There is no separate scoring policy for recoverable delegation failures. Child failure does not forcibly cancel its parent; ordinary dependency failure still cancels downstream nodes.

Researcher analyzes only supplied context. Planned Coder nodes use declared file contracts. The delegation action currently contains goal, capability and acceptance criteria, suitable for Researcher advice; it does not dynamically define production file contracts. This action is enabled in graph negotiation, not the legacy team/single-Agent entry points.
