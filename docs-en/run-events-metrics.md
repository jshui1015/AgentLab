# Checkpoint events and cross-resume metrics

> English counterpart of [the source document](run-events-metrics.md). Documentation review: 2026-11-18. This translation follows the current source document; implementation, regression results, real acceptance and merge status are separate claims.
> Navigation: [Index](../docs/README.md) · [Architecture](architecture.md) · [Custom teams](custom-teams.md) · [Providers](llm-providers.md).

Counts come from attempt_count/revisions; events explain execution. Missing legacy timing means None/N/A, not zero.

The same checkpoint.sqlite JSON transaction saves run_events and timing with nodes, attempts, revisions and continuations. Legacy events/report structure remains.

RunEvent adds seq: assign a fixed ID and increasing sequence at creation, continue from saved maximum. Events: task.started/finished, subtask.attempt.started/finished, human.requested/resolved, run.resumed, revision.started. Pauses do not end tasks/attempts. Repeated unanswered resume adds only run.resumed, not requests/attempts. revision.started is saved with revisions increment, revision_no and affected IDs.

answer/approve/reject still write only approval.sqlite. On resume, Graph reads the actual decision/resolved_at and records human.resolved once per request_id. Events omit answer/question bodies, action arguments and sensitive data. CLI does not dual-write.

Task start includes Graph planning/execution; task.finished follows final state and publishing outcome. Terminal resume still records run.resumed but preserves task.finished ID/time and terminal durations.

## Metrics

```bash
python -m src.cli.app metrics --run-id <运行ID>
```

| Field | Definition |
| --- | --- |
| total_elapsed_seconds | UTC finish minus first start, including human wait/downtime; None before completion |
| active_elapsed_seconds | Persisted per-process monotonic increments; no estimate for unsaved work after kill |
| human_wait_elapsed_seconds | First wait until database resolved_at, or snapshot time if unresolved |
| process_elapsed_seconds | Legacy one-process duration; no stale report substituted for unsafe state |
| cumulative_elapsed_seconds | Compatibility alias for active_elapsed_seconds |

Read counts/timing from the same checkpoint. metrics calls no model, writes no run files and does not query approvals to recalculate; Graph must resume to incorporate decisions. Brief pending checks are active work while still in a human-wait interval, so active/wait may overlap; total minus both is not a general restart-gap formula.

Executions sum current attempt_count; revisions read revisions directly, without event/invalidated-history double counting. Completion is successful/(successful+failed+cancelled), final per-node states including delegated nodes; zero denominator None, waits separate. Legacy snapshots retain counts/process elapsed but new timing is None/N/A.

## Automated acceptance

`python -m unittest tests.test_run_events -v`

Controlled UTC/monotonic timeline: execute 10 seconds and pause; unanswered resumes at 20/30; answer at 40; delayed resume at 60; finish at 65; resume again at 100. Assert total=65, active=15, wait=30, consecutive seq, one request/resolution, Coder attempt=1 and frozen terminal timing. Also test two Coders rerun in one revision, legacy N/A and kill accounting only to the last save. Exact-clock tests do not call real models; real clarification acceptance is separate.

## Historical results

Four clock/interruption/legacy/multi-node-rework tests passed, plus publishing-failure terminal-freeze regression; full suite 271 passed. Real HKGAI run 53d3fc608d314f998de467557aa93dcb passed proactive clarification, two unanswered resumes, CLI answer, new-process continuation, completion and terminal resume. Attempt remained 1, requested/resolved events each once, consecutive seq, unchanged task.finished and metrics. [Evidence](../docs/evidence/real-hkgai-run-events.json).
