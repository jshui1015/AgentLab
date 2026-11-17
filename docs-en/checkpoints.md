# SQLite checkpoints and safe recovery

> English counterpart of [the source document](../docs/checkpoints.md). Documentation review: 2026-11-17. This translation follows the current source document; implementation, regression results, real acceptance and merge status are separate claims.
> Navigation: [Index](README.md) · [Architecture](architecture.md) · [Custom teams](custom-teams.md) · [Providers](llm-providers.md).

Prefer unified run/resume; src.cli.graph remains compatible. Checkpoints also retain planning mode, team, provider, continuations, run_events and timing. Silent cross-provider resume is prohibited.

Start: `python -m src.cli.graph --task tasks/word_count.json`.
Resume: `python -m src.cli.graph --resume <32-character-run-ID>`.

checkpoint.sqlite atomically stores the graph including dynamic children, state, results, dependencies, parent-child relations, revision budget/history, conversation messages, negotiation events, consumed rounds and decisions. Persisted data is JSON, without API keys; resume reloads .env. Completed nodes are skipped, the saved plan is reused without calling Supervisor again, and input files are not recopied. Windows locks prevent concurrent resume of one run.

Saved ordinary messages are not resent. Negotiation continues at the next round and accept/reject decisions are reusable. Rework is committed together with the result after fully applying it; intermediate state is not a new checkpoint. Keep the same code version, working directory and configuration; do not edit the database manually.

Safety boundary: only phase=safe permits continuation. Interruptions inside a handler, help call or nested delegation retain the phase and require review, never automatic replay. Arbitrary Python-action recovery and a force-rerun switch are not provided. An uncertainty window remains between marking execution and committing its result; exactly-once arbitrary external effects are not guaranteed.

If a model response has not been received and saved, recovery may issue it again and incur fees. Exiting before the first plan is saved may leave no recoverable plan. Ctrl+C/termination retains the last complete checkpoint and never turns an interruption into success.

Terminal success/failure can re-export reports but does not retry completed failed nodes. graph.json.elapsed is per-process, not a cross-resume wall-clock total; current cumulative metrics are separate. Databases may contain task content and private messages: do not broadcast them to Agents or commit them.

## Explicit approval waits

Graph can save a known approval wait as a safe checkpoint with the original action, request_id, context, attempt, conversation and persistent workspace. Resume retains the attempt: approval executes, rejection returns to the Agent, UNKNOWN stops for review. Arbitrary handler interruption is still not replayed. See [Graph HITL](graph-hitl.md).
