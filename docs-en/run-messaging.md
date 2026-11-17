# Graph conversations and human messages

> English counterpart of [the source document](run-messaging.md). Documentation review: 2026-11-18. This translation follows the current source document; implementation, regression results, real acceptance and merge status are separate claims.
> Navigation: [Index](../docs/README.md) · [Architecture](architecture.md) · [Custom teams](custom-teams.md) · [Providers](llm-providers.md).

Use group ID for group messages and linked run ID for task status/approvals/resume. Member IDs and runtime roles are separate.

conversations/messages/send operate saved Graph conversations, unlike standalone chat. CLI calls application/messaging.py without parsing/editing checkpoints itself.

## New-run conversations

Default Graph registers human:user, one group with supervisor/researcher/coder/verifier and four direct chats. Custom rosters determine their own group/direct chats. conversations(actor_id) returns membership only. Legacy checkpoints retain their original members/chats; no automatic human migration. Start a new run if human conversations are absent.

```bash
python -m src.cli.app run --task tasks/python_heap.json
python -m src.cli.app conversations --run-id <运行ID> --actor human:user
python -m src.cli.app messages --run-id <运行ID> --actor human:user --conversation <会话ID>
```

messages shows only sent/received messages. Membership alone does not reveal messages addressed to other members. Direct messages are not copied to groups.

## Sending

```bash
# 在 conversations 输出中选择 human:user 与 coder 的 direct 会话
python -m src.cli.app send --run-id <运行ID> --actor human:user --conversation <Coder私聊ID> --to coder --text "请优先检查空堆异常和重复值"

# 群聊中显式指定多个接收者，重复使用 --to
python -m src.cli.app send --run-id <运行ID> --conversation <群聊ID> --to coder --to verifier --text "请分别实现并独立检查边界情况"
```

API/CLI allow human:user only, rejecting --actor coder. This is trusted local identity, not multi-user authentication. Recipients must be explicit, unique and conversation members; content must be nonempty. Runtime binds sender/task ID, Router checks recipients/content/membership, and every send gets a fresh UUID without mutating existing messages.

## Locks and delivery timing

Queries use read_run_checkpoint read-only SQLite without CheckpointStore initialization, model calls or checkpoint/lock creation.

Send requires phase=safe and a released Graph run lock, e.g. after approval exit. Active Graph still holds the lock even if its latest snapshot says safe. Unsafe handler/delegation/UNKNOWN state refuses writes.

Check existing state, acquire the same Graph lock, reload latest checkpoint, then update only negotiation.router. Preserve results/continuations/decisions/metadata. Missing/corrupt/escaped/symlinked checkpoints error rather than initialize a database.

Messages do not wake Agents or change plans/dependencies/approval arguments, nor rerun completed nodes. Completed runs can store messages for audit without producing replies. To influence future execution, send during a safe pause, then decide and resume:

```bash
python -m src.cli.app resume --run-id <运行ID>
```

## Visible Agent context

Negotiator.visible_messages collects all authorized conversations, filters by task ID and sorts time/ID. Negotiation, Researcher and Verifier reuse this history. Resumed Coder loops inject new authorized messages once, tracking delivered IDs. Coder private messages do not enter Verifier context. New messages influence future decisions, not a saved pending action; reject that request first to change it.

These commands are not an immediate-response chat service. Use src.cli.app chat for ordinary continuous Q&A.

## Shared API and tests

```python
list_conversations(run_id, actor_id="human:user")
list_visible_messages(run_id, actor_id, conversation_id)
send_message(run_id, actor_id, conversation_id, recipient_ids, content)
```

get_run_workspace/read_run_checkpoint provide validated paths/read-only snapshots.

```bash
python -m unittest tests.test_messaging -v
python -m unittest tests.test_application_messaging -v
python -m unittest tests.test_cli_messaging -v
python -m unittest discover -s tests -v
```

Tests cover membership, direct/targeted group isolation, anti-impersonation, persistence/locks, read-only queries, legacy/corrupt snapshots and messages delivered into resumed negotiation. Cross-process tests cover the default 5 conversations, private delivery after approval pause and no legacy migration. Historical full suite: 217 passed, including real Docker/local Git; this increment used deterministic models, not new HKGAI calls.

## Launch a task from an existing group

Select its group conversation at a safe checkpoint (e.g. completed run):

```powershell
python -m src.cli.app conversations --run-id <source-run-id>
python -m src.cli.app send --run-id <source-run-id> --conversation <group-id> --start-task --text "Compare Dijkstra and Bellman-Ford, then implement and independently test shortest paths with negative edges in Python."
python -m src.cli.app messages --run-id <source-run-id> --conversation <group-id>
```

The command prints a task message ID before model calls. Retry/synchronize with the same --message-id and text. Source checkpoint stores the request/linked run before execution; the linked run records group origin in checkpoint/report. Approve/resume the linked ID. The group receives status and successful deliverable names. Private chats are ineligible; ordinary sends still require --to. If interrupted after reserving a directory but before the first checkpoint, inspect it before recovery.

## Course roles and follow-ups

```powershell
python -m src.cli.app create-scenario --archive "$HOME/Downloads/Mid_Test.zip" --scenario software
```

Choose software/newsroom/fund. Use printed group/conversation IDs with send --start-task. Plans/messages/execution use supplied member IDs/prompts, runtime grants and normal Git approvals. Standalone runs use the default team.

The same group preserves roster/launch history across tasks, while each task has a workspace/checkpoint. Prior files are not automatically reused. --start-task --continue-latest freezes declared verified artifacts under previous/ and includes recent group-wide messages; retry with the same option/message ID. Explicit text inputs may be added, but undeclared/unverified files do not carry over. --continue-from <verified-run-id> selects an older same-group delivery, mutually exclusive with --continue-latest.

### Custom JSON

```powershell
python -m src.cli.app create-scenario --config docs/examples/custom-team.json
```

A named roster has 3–9 agents, unique lowercase id, title, prompt and runtime role supervisor/researcher/coder/verifier. Exactly one supervisor/final verifier, at least one coder. Supervisor plans, Researcher analyzes, Coder produces/uses granted tools, Verifier checks independently.

tools narrows/selects within role permissions. Coder requires write_file; omitted tools defaults to basic files/clarification, with networking/Python/Git opt-in. Python deliveries require Verifier run_python (default); file reading uses isolated verification. File/network/Git policies still apply. --config replaces --archive/--scenario.

### Extracted course Markdown

create-scenario --roles-file PATH matches a supported 01_role_initialization.md roster and preserves prompts. Optional --scenario verifies a match. Arbitrary custom rosters/grants use JSON.

PowerShell task files: `$task = Get-Content -Raw -Encoding utf8 -LiteralPath "02_task_1.md"`, then send --start-task --text $task with group IDs.
