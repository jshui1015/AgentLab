# Shared run application API

> English counterpart of [the source document](application-runs.md). Documentation review: 2026-11-18. This translation follows the current source document; implementation, regression results, real acceptance and merge status are separate claims.
> Navigation: [Index](../docs/README.md) · [Architecture](architecture.md) · [Custom teams](custom-teams.md) · [Providers](llm-providers.md).

src.application.runs provides synchronous Python functions shared by CLI and Gradio. It neither launches another Python process to reuse business logic, depends on CLI modules, nor prints terminal output. Actual execution still uses Docker subprocesses.

```python
from src.application.runs import (
    start_run, get_run_status, resume_run, get_run_metrics,
)

result = start_run("tasks/python_heap.json", max_revisions=1)
run_id = result["run_id"]
status = get_run_status(run_id)
metrics = get_run_metrics(run_id)
# 需要继续已有任务时：
# result = resume_run(run_id)
```

## Start and resume

- `start_run(task_path, max_revisions=None, *, on_started=None, max_workers=None, group_origin=None, scenario_roles=None)`: resolve relative paths from the project root and reuse planning, negotiation, execution, verification, rework and publishing. An explicit revision budget is an integer 0–3; None uses task configuration. LLM_PROVIDER selects the model; code runs in Docker.
- `resume_run(run_id)`: load the original task, plan and budget, skip completed nodes and do not replan. Only phase=safe permits execution. Unsafe state raises RecoveryRequired without overwriting old reports or replaying work.
- Results are JSON-serializable graph dictionaries plus run_id and workspace.
- Preparation errors (configuration/path/budget/lock conflicts) raise ValueError/OSError. Ordinary execution errors return FAILED and an error. Interruptions propagate while retaining the last checkpoint.
- Start/resume hold a write lock through execution and report publishing: msvcrt on Windows, fcntl on Linux/macOS. Reports publish by temporary-file replacement.

src.cli.graph retains its old arguments and directly calls these functions. Agent construction/execution is in orchestration/runtime.py; src.cli.main re-exports compatibility functions.

## Status

get_run_status reads checkpoint.sqlite and graph.json only: no key loading, model request or database creation.

| Field | Meaning |
| --- | --- |
| run_id / task_id / workspace | Identity and run directory |
| status | Overall state of the latest persisted snapshot |
| subtasks | Node state including cumulative attempt_count |
| revision_count | Shared graph revision count |
| checkpoint_phase | Phase, or None without a checkpoint |
| can_resume | Safe boundary, not proof that no other writer exists |
| requires_review | Execution state that cannot be replayed automatically |
| source | checkpoint or graph |
| process_elapsed_seconds | Report duration matching the node snapshot, else None |
| error | Matching overall report error, else None |
| node_errors | Current failed-node errors/verification feedback keyed by ID |

Nodes and revision counts prefer the checkpoint. A report contributes terminal state, errors and elapsed time only when nodes/counts match and the boundary is safe; otherwise aggregate checkpoint nodes so an old success cannot hide a later interruption. A failed run with only graph.json remains queryable.

RUNNING is the last persisted state, not process-liveness proof. Planning may have only an empty checkpoint, producing “no queryable snapshot yet.” Corruption and ID mismatches produce explicit errors.

## Metrics from the same snapshot

| Field | Definition |
| --- | --- |
| node_count | All current graph nodes, including delegated/failed/cancelled nodes |
| node_status_counts | Count per present status |
| terminal_node_count | SUCCEEDED + FAILED + CANCELLED |
| succeeded_node_count | SUCCEEDED |
| completion_rate | succeeded / terminal; None for zero denominator |
| execution_count | Sum of current attempt_count, including rework |
| node_execution_counts | Node ID → cumulative attempts |
| revision_count | Graph rework rounds, not sum of rerun nodes |
| process_elapsed_seconds | Matching current-process report duration |
| total_elapsed_seconds | UTC finish minus first start; None if unfinished/unknown |
| active_elapsed_seconds | Persisted sum of per-process monotonic increments |
| human_wait_elapsed_seconds | Wait until actual decision resolved_at, or snapshot time while unresolved |
| cumulative_elapsed_seconds | Compatibility alias of active_elapsed_seconds; None for legacy records |

Executions count handler entries, including interrupted attempts, not tool calls. Negotiation rejection can fail a node with zero attempts. Invalidated history is audit-only and is not added again.

## Validation

```bash
python -m unittest discover -s tests -p test_application_runs.py -v
python -m unittest discover -s tests -p test_checkpoints.py -v
```

Application tests use real scheduling, SQLite and artifact handoff with model/tools substituted; no API/Docker required for these tests. Full discovery still includes Docker integration. See [CLI](cli.md).

on_started(run_id) notifies callers before execution, letting chat save a link. Coder tools and approval waits are integrated; see [Graph HITL](graph-hitl.md). Messaging uses validated get_run_workspace/read_run_checkpoint rather than private path helpers; see [run messaging](run-messaging.md). See [events/metrics](run-events-metrics.md) for timing. Optional permission_policy.fetch_url persists with Task; resume does not reload changed original JSON. See [one-action permissions](one-action-permissions.md).
