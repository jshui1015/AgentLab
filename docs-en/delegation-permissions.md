# Delegation authorization policy

> English counterpart of [the source document](delegation-permissions.md). Documentation review: 2026-11-18. This translation follows the current source document; implementation, regression results, real acceptance and merge status are separate claims.
> Navigation: [Index](../docs/README.md) · [Architecture](architecture.md) · [Custom teams](custom-teams.md) · [Providers](llm-providers.md).

Member identities are configurable, but runtime roles and delegation remain controlled. A job prompt cannot add tools or expand delegation scope.

Before creating a child, GraphScheduler applies DelegationPolicy: the sender must have delegate_task in allowed_tools, the requested capability must belong to the recipient, and sender role/requested capability/recipient role must match an authorized triple. The model cannot change grants. Unlisted triples deny by default; the recipient must have a handler and cannot be the sender.

Default rules: Coder → Researcher, Verifier → Researcher, Supervisor → Researcher/Coder/Verifier. Researcher has no delegation grant and cannot acquire execution capabilities by delegating to Coder. Trusted runtime code may supply a rule set; an empty set denies all.

After authorization, total-node, per-parent and depth budgets still apply. Only a fully validated request creates a child. Denials become next-round feedback to the parent, without a child or recipient execution; the parent may accept its original task.

graph.json events include delegation.denied and delegation.authorized, recording sender, capability, recipient when authorized, and child ID. This authorizes task creation during negotiation, not specific tool use or HITL bypass.

The dynamic CLI explicitly grants delegate_task to Coder, Verifier and Supervisor. Executors must enforce their tool grants independently. Run `python -m src.cli.graph --task tasks/word_count.json`.
