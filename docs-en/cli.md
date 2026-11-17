# Unified CLI

> English counterpart of [the source document](cli.md). Documentation review: 2026-11-18. This translation follows the current source document; implementation, regression results, real acceptance and merge status are separate claims.
> Navigation: [Index](../docs/README.md) · [Architecture](architecture.md) · [Custom teams](custom-teams.md) · [Providers](llm-providers.md).

Run from the project root without new core Python dependencies. CLI calls application APIs for runs, chat and human requests; runs.py handles arguments and formatting.py presentation. Commands also include create-scenario, conversations, messages and send; use --text for messages and --start-task for group execution.

```bash
# 按 LLM_PROVIDER 调用真实模型 / Docker，消耗 API 额度；同步运行到完成或退出
python -m src.cli.app run --task tasks/python_heap.json --max-revisions 1

# 将占位符替换成返回的 32 位小写十六进制运行 ID
python -m src.cli.app status --run-id <运行ID>
python -m src.cli.app metrics --run-id <运行ID>
python -m src.cli.app resume --run-id <运行ID>
```

Without --task, run uses tasks/word_count.json; the documented default revision budget is 1. python -m src.cli is an alias. Legacy src.cli.graph --task / --resume remains supported.

## Status

status displays overall state, checkpoint phase, resumability, and each node's ID, assigned identity, state, cumulative attempts, inputs and outputs. Default execution roles include researcher/coder/verifier; custom teams show member IDs.

Unsafe phases such as handler:<node-ID> request manual review and reject automatic replay. Output shows overall and current failed-node errors, not private message bodies or full audits. This is the latest saved snapshot, not process-liveness detection. can_resume means safe boundary, subject to locks and other checks.

A valid graph.json without a checkpoint is queryable but not resumable. Missing snapshots, corruption or invalid IDs return nonzero without creating run directories/databases.

## Metrics

- Total/succeeded/failed/cancelled/waiting nodes.
- Completion = successful / terminal nodes (SUCCEEDED, FAILED, CANCELLED), including delegated nodes. Waiting, RUNNING and PENDING are excluded; zero denominator displays N/A.
- Cumulative handler attempts and graph-wide revisions.
- Current-process duration matching the snapshot, or N/A if absent/stale.
- Cross-resume total, active and human-wait durations. Unfinished total or missing historical timing displays N/A.

WAITING_* includes human/approval/dependency waits, not PENDING. Attempt counts are not tool-call counts. status and metrics do not read model settings, call models or modify run directories.

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Successful query, or run/resume SUCCEEDED/WAITING_APPROVAL/WAITING_HUMAN |
| 1 | Failed/cancelled execution or another abnormal result |
| 2 | Argument/application error: missing ID, missing run, corruption or unsafe resume |
| 130 | User interruption |

Successfully querying a failed task still returns 0; failure appears in the output.

## Scope and tests

requests/answer/approve/reject query or save decisions through role 2's service. Graph resumes explicit approval waits at the original action; unknown execution needs review. See [human requests](human-requests.md).

Tests: `python -m unittest tests.test_cli_app -v` and `python -m unittest discover -s tests -p test_cli.py -v`. Temporary SQLite/reports cover dispatch, normal/error output, read-only queries and legacy compatibility without a real model.

## Chat and run messages

`python -m src.cli.app chat` uses the selected provider, supports --session-id and explicit /run. See [chat](chat.md).

conversations/messages/send support run groups and direct chats as human:user. Default teams have a human group plus four direct chats; custom rosters determine their own chats. Legacy runs are not migrated. Sending requires a safe checkpoint and free lock; it does not automatically wake Agents. See [run messaging](run-messaging.md).

run --workers 1..4 controls independent-node parallelism (default 2); resume retains it. Eligible small algorithms use a two-node short plan. See [performance](graph-performance.md).
