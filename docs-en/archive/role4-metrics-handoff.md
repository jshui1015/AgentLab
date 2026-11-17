# Role 4 handoff: cross-resume metrics and real Git approvals

> Archived English counterpart of [the source](../../docs/archive/role4-metrics-handoff.md), reviewed 2026-11-18. The original dates, version claims, figures and command examples are historical, not present-day guarantees.
> [English index](../README.md) · [Current architecture](../architecture.md) · [Archive index](README.md).

This historical acceptance used real HKGAI, Graph/CLI/ToolExecutor and a local bare Git remote; it did **not** push to external GitHub. Script: `python scripts/real_git_metrics_acceptance.py`, task `tasks/git_metrics_approval.json`. The script refuses to reuse existing `runs/git-metrics-acceptance/{approve,reject}.git`; preserve prior evidence and choose a fresh remote to rerun. The then-current model used `AI_REVIEW_*`; modern runs use `LLM_PROVIDER`. API quota/token costs were not recorded.

## Metric contract

`execution_count` sums current node `attempt_count`; `node_execution_counts` groups by node ID. Approval/clarification resumes do not add attempts. `revision_count` is scheduler `revisions`, one per revision round even if several nodes rerun. `terminal_node_count` = succeeded+failed+cancelled; `completion_rate` = succeeded/terminal, `None` if no terminal nodes; waiting nodes are separate. `total_elapsed_seconds` is first UTC start to final UTC finish, including human wait/offline time, `None` until terminal. `active_elapsed_seconds` sums monotonic in-process work through last persisted checkpoint, so a killed process loses unsaved time. `human_wait_elapsed_seconds` spans first wait until approval-store `resolved_at` or snapshot time. `process_elapsed_seconds` is the current process only; legacy `cumulative_elapsed_seconds` aliases active time, not wall-clock total. Legacy checkpoints without timing return `None`/N/A rather than fabricated zero; existing counts and known single-process time remain. A resume may briefly count as both active and waiting, so the three durations need not add up exactly.

Run status, continuations, revisions, timing and `run_events` are atomic in one SQLite snapshot; older `events` remain readable. New events get a stable ID and increasing `seq` after recovery. `task.started/finished` occur once; pauses do not finish; attempt start/finish reflect true attempts; `human.requested/resolved` deduplicate by request ID; `run.resumed` records every successful reload; `revision.started` records revision number and affected IDs. Events store request ID/type/status/time but not human text or sensitive arguments. CLI only updates approval DB; Graph reads the decision and `resolved_at` on resume to add the resolution event.

## Historical real results

| Path | Run ID | Status | Wall-clock | Active | Human wait | Remote commit |
| --- | --- | --- | ---: | ---: | ---: | --- |
| Approve | `74fb9721902a4561b2574133ed9cd952` | SUCCEEDED | 27.698582 s | 25.091948 s | 2.390968 s | yes |
| Reject | `ea1adcbbdd4a4813bfd7b25891b66126` | SUCCEEDED | 24.507051 s | 21.973260 s | 2.335973 s | no |

Both runs contained one request/resolution, Coder attempt 1, revision 0 and stable finish event/timing after another resume. **Reject SUCCEEDED means a compliant local report with no push**, not a successful push. Other evidence: `docs/evidence/real-git-approval-metrics.json`, `real-hkgai-run-events.json`, controlled-clock event tests and [current metric explanation](../run-events-metrics.md). The historical baseline commit was `8250148c009d33589fb7a37c9dac2d8dd4464bbb`; test files were dirty/uncommitted at the time. The digests and JSON data below locate that precise revision, not a current frozen baseline.

## Version digests (original JSON)

```json
{
  "base_commit": "8250148c009d33589fb7a37c9dac2d8dd4464bbb",
  "changes_committed": false,
  "file_sha256": {
    "src/orchestration/run_events.py": "e14912a8862e4234f7d51b8a1768027bb5c4b9e1b3abef3953469f05046db41f",
    "src/orchestration/scheduler.py": "7d5a15363843124484f419116a1d6b1459d2b6e982b4726d9ba7622167635e5c",
    "src/application/runs.py": "8b6cf4143869c7ff5e582ef37380327ee3a7aa15db9b95940008667fa956dabd",
    "src/cli/formatting.py": "f160811388602324dca3c39103d0eaa698e124fd6085e76826840e9d678ea456",
    "scripts/real_git_metrics_acceptance.py": "d6c93c853f49069e6e7546711bae2eaf583b7d9df81375537350c3764c8f8f02",
    "tasks/git_metrics_approval.json": "3e450bc291d7f1f580970660bbc2544923c911fa896696048f762da58282dbce"
  }
}
```

## Cross-machine raw acceptance record (original JSON)

```json
{
  "real_hkgai": true,
  "git_remote": "local bare test repositories, no GitHub writes",
  "scenarios": [
    {
      "decision": "approve",
      "run_id": "74fb9721902a4561b2574133ed9cd952",
      "request_id": "e7405508825149f8851031d8a3285f89",
      "metrics": {
        "run_id": "74fb9721902a4561b2574133ed9cd952",
        "status": "SUCCEEDED",
        "node_count": 2,
        "node_status_counts": {
          "SUCCEEDED": 2
        },
        "terminal_node_count": 2,
        "succeeded_node_count": 2,
        "completion_rate": 1.0,
        "execution_count": 2,
        "node_execution_counts": {
          "coder-1": 1,
          "verifier-1": 1
        },
        "revision_count": 0,
        "process_elapsed_seconds": 13.23176052799954,
        "cumulative_elapsed_seconds": 25.09194759899856,
        "total_elapsed_seconds": 27.698582,
        "active_elapsed_seconds": 25.09194759899856,
        "human_wait_elapsed_seconds": 2.390968
      },
      "run_events": [
        {
          "task_id": "74fb9721902a4561b2574133ed9cd952",
          "event_type": "task.started",
          "actor_id": "supervisor",
          "subtask_id": null,
          "data": {},
          "id": "e0be0294ddd64856af39bb9e026b0856",
          "created_at": "2026-11-13T06:17:06.157458+00:00",
          "schema_version": "1.0",
          "seq": 1
        },
        {
          "task_id": "74fb9721902a4561b2574133ed9cd952",
          "event_type": "subtask.attempt.started",
          "actor_id": "coder",
          "subtask_id": "coder-1",
          "data": {
            "attempt": 1
          },
          "id": "cc22c8313e6341678d7810e73d4681dd",
          "created_at": "2026-11-13T06:17:14.294835+00:00",
          "schema_version": "1.0",
          "seq": 2
        },
        {
          "task_id": "74fb9721902a4561b2574133ed9cd952",
          "event_type": "human.requested",
          "actor_id": "coder",
          "subtask_id": "coder-1",
          "data": {
            "request_id": "e7405508825149f8851031d8a3285f89",
            "request_type": "approval",
            "status": "PENDING",
            "attempt": 1
          },
          "id": "7b4fbf2dc96f44cbaf2e016d288c0bd0",
          "created_at": "2026-11-13T06:17:17.325247+00:00",
          "schema_version": "1.0",
          "seq": 3
        },
        {
          "task_id": "74fb9721902a4561b2574133ed9cd952",
          "event_type": "run.resumed",
          "actor_id": "supervisor",
          "subtask_id": null,
          "data": {},
          "id": "c7624e4a988f450c8c440dccd0cb8309",
          "created_at": "2026-11-13T06:17:18.280403+00:00",
          "schema_version": "1.0",
          "seq": 4
        },
        {
          "task_id": "74fb9721902a4561b2574133ed9cd952",
          "event_type": "run.resumed",
          "actor_id": "supervisor",
          "subtask_id": null,
          "data": {},
          "id": "970b9912933748e7b5d6aaaff78d2aaa",
          "created_at": "2026-11-13T06:17:20.640863+00:00",
          "schema_version": "1.0",
          "seq": 5
        },
        {
          "task_id": "74fb9721902a4561b2574133ed9cd952",
          "event_type": "human.resolved",
          "actor_id": "coder",
          "subtask_id": "coder-1",
          "data": {
            "request_id": "e7405508825149f8851031d8a3285f89",
            "request_type": "approval",
            "status": "APPROVED",
            "attempt": 1,
            "resolved_at": "2026-11-13T06:17:19.716215+00:00"
          },
          "id": "3146341e6ece40f9a84f5aaab65f7604",
          "created_at": "2026-11-13T06:17:19.716215+00:00",
          "schema_version": "1.0",
          "seq": 6
        },
        {
          "task_id": "74fb9721902a4561b2574133ed9cd952",
          "event_type": "subtask.attempt.finished",
          "actor_id": "coder",
          "subtask_id": "coder-1",
          "data": {
            "attempt": 1,
            "status": "SUCCEEDED"
          },
          "id": "ac7aa3e1fef948bd9a917d8b4ccaceee",
          "created_at": "2026-11-13T06:17:28.698255+00:00",
          "schema_version": "1.0",
          "seq": 7
        },
        {
          "task_id": "74fb9721902a4561b2574133ed9cd952",
          "event_type": "subtask.attempt.started",
          "actor_id": "verifier",
          "subtask_id": "verifier-1",
          "data": {
            "attempt": 1
          },
          "id": "bc0e00438fb346cf9aca3604a3446459",
          "created_at": "2026-11-13T06:17:29.688554+00:00",
          "schema_version": "1.0",
          "seq": 8
        },
        {
          "task_id": "74fb9721902a4561b2574133ed9cd952",
          "event_type": "subtask.attempt.finished",
          "actor_id": "verifier",
          "subtask_id": "verifier-1",
          "data": {
            "attempt": 1,
            "status": "SUCCEEDED"
          },
          "id": "dc4018fd783547a08c093892532af576",
          "created_at": "2026-11-13T06:17:33.763305+00:00",
          "schema_version": "1.0",
          "seq": 9
        },
        {
          "task_id": "74fb9721902a4561b2574133ed9cd952",
          "event_type": "task.finished",
          "actor_id": "supervisor",
          "subtask_id": null,
          "data": {
            "status": "SUCCEEDED"
          },
          "id": "49fdad35365943098ee66069d2535816",
          "created_at": "2026-11-13T06:17:33.856040+00:00",
          "schema_version": "1.0",
          "seq": 10
        },
        {
          "task_id": "74fb9721902a4561b2574133ed9cd952",
          "event_type": "run.resumed",
          "actor_id": "supervisor",
          "subtask_id": null,
          "data": {},
          "id": "9af199d1cae64e8d89ca9660edab3147",
          "created_at": "2026-11-13T06:17:34.724314+00:00",
          "schema_version": "1.0",
          "seq": 11
        }
      ],
      "resolved_at": "2026-11-13T06:17:19.716215+00:00",
      "remote_has_commit": true,
      "terminal_metrics_preserved": true,
      "task_finished_preserved": true
    },
    {
      "decision": "reject",
      "run_id": "ea1adcbbdd4a4813bfd7b25891b66126",
      "request_id": "54c0f62c2b17426292c2e5d98cf39a67",
      "metrics": {
        "run_id": "ea1adcbbdd4a4813bfd7b25891b66126",
        "status": "SUCCEEDED",
        "node_count": 2,
        "node_status_counts": {
          "SUCCEEDED": 2
        },
        "terminal_node_count": 2,
        "succeeded_node_count": 2,
        "completion_rate": 1.0,
        "execution_count": 2,
        "node_execution_counts": {
          "coder-1": 1,
          "verifier-1": 1
        },
        "revision_count": 0,
        "process_elapsed_seconds": 7.88918765499966,
        "cumulative_elapsed_seconds": 21.973259634999522,
        "total_elapsed_seconds": 24.507051,
        "active_elapsed_seconds": 21.973259634999522,
        "human_wait_elapsed_seconds": 2.335973
      },
      "run_events": [
        {
          "task_id": "ea1adcbbdd4a4813bfd7b25891b66126",
          "event_type": "task.started",
          "actor_id": "supervisor",
          "subtask_id": null,
          "data": {},
          "id": "6282a29f00734e8d8744d60e4bcde920",
          "created_at": "2026-11-13T06:17:35.752274+00:00",
          "schema_version": "1.0",
          "seq": 1
        },
        {
          "task_id": "ea1adcbbdd4a4813bfd7b25891b66126",
          "event_type": "subtask.attempt.started",
          "actor_id": "coder",
          "subtask_id": "coder-1",
          "data": {
            "attempt": 1
          },
          "id": "a77d7cd5145348d1b71f77e562b05185",
          "created_at": "2026-11-13T06:17:46.726620+00:00",
          "schema_version": "1.0",
          "seq": 2
        },
        {
          "task_id": "ea1adcbbdd4a4813bfd7b25891b66126",
          "event_type": "human.requested",
          "actor_id": "coder",
          "subtask_id": "coder-1",
          "data": {
            "request_id": "54c0f62c2b17426292c2e5d98cf39a67",
            "request_type": "approval",
            "status": "PENDING",
            "attempt": 1
          },
          "id": "0f012cbbc96145788eec5eded9ecd556",
          "created_at": "2026-11-13T06:17:49.275935+00:00",
          "schema_version": "1.0",
          "seq": 3
        },
        {
          "task_id": "ea1adcbbdd4a4813bfd7b25891b66126",
          "event_type": "run.resumed",
          "actor_id": "supervisor",
          "subtask_id": null,
          "data": {},
          "id": "1d65e9dcd74f48d1a5d389cac5a2d284",
          "created_at": "2026-11-13T06:17:50.344044+00:00",
          "schema_version": "1.0",
          "seq": 4
        },
        {
          "task_id": "ea1adcbbdd4a4813bfd7b25891b66126",
          "event_type": "run.resumed",
          "actor_id": "supervisor",
          "subtask_id": null,
          "data": {},
          "id": "491a3be8df1f4279b9baf82cde0e6993",
          "created_at": "2026-11-13T06:17:52.382491+00:00",
          "schema_version": "1.0",
          "seq": 5
        },
        {
          "task_id": "ea1adcbbdd4a4813bfd7b25891b66126",
          "event_type": "human.resolved",
          "actor_id": "coder",
          "subtask_id": "coder-1",
          "data": {
            "request_id": "54c0f62c2b17426292c2e5d98cf39a67",
            "request_type": "approval",
            "status": "REJECTED",
            "attempt": 1,
            "resolved_at": "2026-11-13T06:17:51.611908+00:00"
          },
          "id": "66a59e50105843418cd647c9e63a6c0e",
          "created_at": "2026-11-13T06:17:51.611908+00:00",
          "schema_version": "1.0",
          "seq": 6
        },
        {
          "task_id": "ea1adcbbdd4a4813bfd7b25891b66126",
          "event_type": "subtask.attempt.finished",
          "actor_id": "coder",
          "subtask_id": "coder-1",
          "data": {
            "attempt": 1,
            "status": "SUCCEEDED"
          },
          "id": "010390a0de53402582fa382de3ce331c",
          "created_at": "2026-11-13T06:17:55.222490+00:00",
          "schema_version": "1.0",
          "seq": 7
        },
        {
          "task_id": "ea1adcbbdd4a4813bfd7b25891b66126",
          "event_type": "subtask.attempt.started",
          "actor_id": "verifier",
          "subtask_id": "verifier-1",
          "data": {
            "attempt": 1
          },
          "id": "0a6818cc130f4375a405bcc0a7a8f177",
          "created_at": "2026-11-13T06:17:57.134790+00:00",
          "schema_version": "1.0",
          "seq": 8
        },
        {
          "task_id": "ea1adcbbdd4a4813bfd7b25891b66126",
          "event_type": "subtask.attempt.finished",
          "actor_id": "verifier",
          "subtask_id": "verifier-1",
          "data": {
            "attempt": 1,
            "status": "SUCCEEDED"
          },
          "id": "1bccca05b5874c52b8ddb469008f4a35",
          "created_at": "2026-11-13T06:18:00.161940+00:00",
          "schema_version": "1.0",
          "seq": 9
        },
        {
          "task_id": "ea1adcbbdd4a4813bfd7b25891b66126",
          "event_type": "task.finished",
          "actor_id": "supervisor",
          "subtask_id": null,
          "data": {
            "status": "SUCCEEDED"
          },
          "id": "ae48f1e9c38e4f8db6189c5e9de7ee5b",
          "created_at": "2026-11-13T06:18:00.259325+00:00",
          "schema_version": "1.0",
          "seq": 10
        },
        {
          "task_id": "ea1adcbbdd4a4813bfd7b25891b66126",
          "event_type": "run.resumed",
          "actor_id": "supervisor",
          "subtask_id": null,
          "data": {},
          "id": "4d0c5b67c5ae45ccb7e4e7a404eb414b",
          "created_at": "2026-11-13T06:18:01.085197+00:00",
          "schema_version": "1.0",
          "seq": 11
        }
      ],
      "resolved_at": "2026-11-13T06:17:51.611908+00:00",
      "remote_has_commit": false,
      "terminal_metrics_preserved": true,
      "task_finished_preserved": true
    }
  ],
  "version": {
    "base_commit": "8250148c009d33589fb7a37c9dac2d8dd4464bbb",
    "changes_committed": false,
    "file_sha256": {
      "src/orchestration/run_events.py": "e14912a8862e4234f7d51b8a1768027bb5c4b9e1b3abef3953469f05046db41f",
      "src/orchestration/scheduler.py": "7d5a15363843124484f419116a1d6b1459d2b6e982b4726d9ba7622167635e5c",
      "src/application/runs.py": "8b6cf4143869c7ff5e582ef37380327ee3a7aa15db9b95940008667fa956dabd",
      "src/cli/formatting.py": "f160811388602324dca3c39103d0eaa698e124fd6085e76826840e9d678ea456",
      "scripts/real_git_metrics_acceptance.py": "d6c93c853f49069e6e7546711bae2eaf583b7d9df81375537350c3764c8f8f02",
      "tasks/git_metrics_approval.json": "3e450bc291d7f1f580970660bbc2544923c911fa896696048f762da58282dbce"
    }
  }
}
```

At handoff, a coordination message to role 4 was queued while the target daemon was offline; receipt had not yet been confirmed. The numbers and recorded statuses above are the actual historical samples, not a claim of a new acceptance run.
