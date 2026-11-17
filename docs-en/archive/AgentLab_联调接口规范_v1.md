# AgentLab integration interface specification v1

> English counterpart of [the source document](../../docs/archive/AgentLab_联调接口规范_v1.md). Documentation review: 2026-11-18. Archived phase record (2026-11-18): original scope, figures and conclusions retained. Historical record / phase baseline: original scope, test counts and conclusions are retained. They are not claims about the current feature limits or latest acceptance results.
> Navigation: [Index](../README.md) · [Architecture](../architecture.md) · [Custom teams](../custom-teams.md) · [Providers](../llm-providers.md).

Baseline for contributors 1–4. Signatures/new fields are agreed contracts; repository code is authoritative. Reuse HumanRequest, RunEvent, ToolResult and graph --resume.

## 1. Clarification, approval and recovery

| Interface | Inputs/behavior | Owner |
| --- | --- | --- |
| list_requests(task_id, status="PENDING") | Authorized request ID/node/type/question/state; approvals also show proposed action/arguments | Role 2 API, role 1 CLI |
| answer_request(task_id, request_id, answer) | Nonempty answer, PENDING→ANSWERED; deliver to originating Agent on resume | Role 2 persists, role 1 delivers |
| decide_approval(task_id, request_id, decision, reason=None) | approve/reject → APPROVED/REJECTED; rejection reason returns on resume | Role 2 validates/persists, role 1 CLI |
| graph --resume <run-ID> | Load SQLite; pending remains waiting; saved decision continues the corresponding node/action, skipping completed work; uncertain execution requires review | Role 1 |

WAITING_HUMAN is clarification, WAITING_APPROVAL approval. Serial scheduling checkpoints and returns CLI at a wait. Replies/decisions only save; resume continues. Identical decisions return existing results, conflicts error.

## 2. Workspace and artifact access

| Interface | Behavior |
| --- | --- |
| open_workspace(task_id, subtask_id, attempt, actor_id) | Runtime-bound identity; separate execution directory with temporary/declared outputs |
| stage_inputs(workspace, input_refs) | Only declared task/direct-valid-dependency inputs, read-only; mounts scoped to workspace; check relative and resolved paths |
| publish_artifacts(workspace, output_paths) | Publish accepted artifacts with ID/producer/attempt/path/digest; downstream receives copies by reference |

Rework uses new workspaces; old artifacts stay auditable but leave valid handoff lists. Role 1 decides validity; role 2 enforces isolation/read-only/access.

## 3. Approval and execution states

Approval PENDING→APPROVED/REJECTED; clarification PENDING→ANSWERED. Execution is tracked separately.

| Interface | Behavior |
| --- | --- |
| request_approval(context, action) | Save argument snapshot/digest; return request_id bound to task/node/attempt/Agent/actual target |
| execute_action(context, action, approval_id=None) | Check identity/grants/workspace, then approval/digest; changes require new approval; return execution_id/ToolResult |
| get_execution(execution_id) | RUNNING/SUCCEEDED/FAILED/UNKNOWN plus known result; reuse on resume; possible external effect without saved result becomes UNKNOWN for review |

One approval corresponds to one execution. Role 2 persists/consumes before calling tools; role 1 displays, saves waiting position and resumes.

## 4. Agent memory

| Interface | Behavior |
| --- | --- |
| retrieve_memory(actor_id, role, query, limit=3) | Runtime identity; search goal/criteria before execution, isolated to that Agent by default; return memory ID/summary/source task |
| record_experience(actor_id, experience) | After final review/termination, record task/node/attempt/outcome/feedback/reusable lessons; distinguish accepted success from failure |
| memory_mode=on/off | off skips reads/writes; experiments record initial memory version and isolate writes |

Deduplicate (actor_id, task_id, subtask_id, attempt). Store curated experience/references, not secrets/private bodies/approval parameters. Role 3 backend, role 1 integration, role 4 event-based evaluation.

## 5. Events

Retain RunEvent id/task_id/subtask_id/actor_id/event_type/created_at/schema_version/data; add monotonic per-run seq. UTC timestamps, continued seq after resume, deduplicate (task_id,id). Persist state/events together.

| Event | Minimum data |
| --- | --- |
| task.started/finished | status on finish |
| subtask.attempt.started/finished | attempt; status/elapsed_seconds on finish |
| human.requested/resolved | request_id, kind, status |
| run.resumed | Checkpoint position |
| revision.started | revision_no, affected node IDs |
| artifact.published/invalidated | Artifact ID/path/attempt |
| memory.retrieved/recorded | Memory IDs/count/mode |

Evaluation events store necessary state/references only. Read sensitive content through its permission-checked API.

## 6. Metrics

| Metric | Rule |
| --- | --- |
| Task completion | Successful / terminal tasks (success/failure/cancel), waits separate |
| Subtask completion | Final successful / terminal IDs, including delegation; one final state per ID, no rework double count |
| Total elapsed | First start to terminal wall clock, including human wait/process downtime |
| Active elapsed | Sum actual work across processes, excluding normal wait/downtime; node sums include rework attempts |
| Revision count | One per formally started round, even if multiple nodes rerun |

Report numerator/denominator and N/A for zero. Legacy graph.json.elapsed is per-process; role 1 integrates cross-resume statistics for role 4.

## 7. Integration cases

1. Coder reads valid upstream artifacts, requests push, CLI approves/resumes, runtime executes once, Verifier accepts and experience is written to the correct Agent.
2. Reject branch: no tool execution and reason reaches Agent.
3. Rework: only new valid artifacts reach downstream, old references invalidated, one graph revision.
4. Restart at human wait: recover request/execution records without duplicate completed actions/events.

Finalize the formal task set/pass criteria after integration trials.
