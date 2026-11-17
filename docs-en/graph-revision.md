# Bounded rework in the dynamic Graph

> English counterpart of [the source document](../docs/graph-revision.md). Documentation review: 2026-11-17. This translation follows the current source document; implementation, regression results, real acceptance and merge status are separate claims.
> Navigation: [Index](README.md) · [Architecture](architecture.md) · [Custom teams](custom-teams.md) · [Providers](llm-providers.md).

revisions counts graph-wide rework rounds, not rerun nodes. Approval/clarification resume is not rework; repeated terminal resume must preserve terminal metrics.

`python -m src.cli.graph --task tasks/word_count.json --max-revisions 1`

Default: one revision (initial attempt plus one rerun). --max-revisions accepts 0–3 and is shared by the whole graph, not each Verifier. max_attempts follows the budget. Rejected negotiation does not add an execution attempt, but reopening negotiation still consumes the global revision budget.

Only a registered verifier returning success=false and revision_required=true triggers rework. Explicit verification failure/missing artifacts qualifies; network, format and executor exceptions do not masquerade as verification failure. Other roles cannot trigger upstream reruns by returning that field.

The runtime finds Coders upstream of the failed Verifier; models cannot nominate arbitrary IDs. It clears current results for affected Coders, transitive downstream nodes and related delegated parent/child tasks, records NEEDS_REVISION and result.invalidated, then queues PENDING. Independent branches and unaffected analysis remain. __revision__ supplies failure feedback on rerun, with fresh negotiation. Delegated results regenerate recursively; invalidated_results is audit-only, never current dependency input.

This is conservative: all relevant upstream Coders rerun, without precise blame assignment. Children regenerate before parent execution; existing children are not duplicated, though models may create more within remaining global budgets. Authorization, candidate, depth and quantity limits remain.

Exhausted revision budget yields FAILED and revision.exhausted. graph.json includes revision_count, invalidated_results and cumulative attempt_count. Coder workspaces persist per attempt; current and invalidated results remain auditable.

Nodes execute their own input/output/acceptance contracts. Downstream uses current dependency artifacts and errors if they are absent; old artifacts are audit-only. See [checkpoints](checkpoints.md) for process recovery.
