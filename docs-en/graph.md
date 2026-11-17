# Dynamic task Graph

> English counterpart of [the source document](graph.md). Documentation review: 2026-11-18. This translation follows the current source document; implementation, regression results, real acceptance and merge status are separate claims.
> Navigation: [Index](../docs/README.md) · [Architecture](architecture.md) · [Custom teams](custom-teams.md) · [Providers](llm-providers.md).

The default four roles are a default team, not a four-member requirement. Custom teams register actual members and use model planning; team size, node count and parallelism differ. See [custom teams](custom-teams.md).

Run `python -m src.cli.graph --task tasks/python_heap.json --max-revisions 1` with .env, Docker and the provider selected by LLM_PROVIDER (HKGAI/DeepSeek).

The current Supervisor prompt requests at most 8 subtasks, a planning budget rather than fixed membership. Each declares id, goal, capability, dependencies, inputs, outputs and acceptance_criteria. New plans need at least one Coder and one final Verifier. Each output has one Coder producer. Inputs reference task inputs or valid direct-dependency artifacts. The final Verifier directly depends on final producers and covers other nodes. Validate before execution.

Coder nodes implement their own contracts and local verification. Downstream receives only valid declared inputs/artifacts; missing material errors. The final Verifier reviews the complete delivery. Rework invalidates affected results. graph.json/checkpoint.sqlite retain the run; --resume continues safe state.

Read [negotiation](negotiation.md), [delegation](delegation.md), [verification](agent-verification.md), [rework](graph-revision.md) and [recovery](checkpoints.md). The [integration baseline](archive/AgentLab_联调接口规范_v1.md) defines historical contracts. [Graph HITL](graph-hitl.md) is integrated; cumulative metrics exist. Graph memory adaptation exists, but backend integration/control experiments remain.
