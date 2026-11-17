# Shared data protocol v1.0

> English counterpart of [the source document](public-protocol.md). Documentation review: 2026-11-18. This translation follows the current source document; implementation, regression results, real acceptance and merge status are separate claims.
> Navigation: [Index](../docs/README.md) · [Architecture](architecture.md) · [Custom teams](custom-teams.md) · [Providers](llm-providers.md).

Initial four-contributor interface baseline, not current feature limits. Import shared standard-library dataclasses from src.orchestration.models. Routing/scheduling/approval/isolation now exist; code and current architecture determine actual fields.

## Structures and owners

| Type | Meaning/key fields | Integrating contributor |
| --- | --- | --- |
| Task | id, goal, workspace, input/output, validator, status, conversation_id | 1, 4 |
| SubTask | task_id, assigned_agent_id, dependencies, acceptance_criteria, attempt_count, max_attempts, delegation_depth | 1 |
| AgentProfile | identity, role, capabilities, allowed_tools | 1, 2, 3 |
| Conversation | direct/group, member_ids | 1, 4 |
| Message | conversation_id, sender_id, recipient_ids, content, kind, task/artifact references | 1, 4 |
| Action / ToolResult | Existing action/result contracts | 2 |
| Artifact | task_id, owner_agent_id, relative_path, subtask_id | 2, 3 |
| VerificationResult | passed, feedback, optional score/evidence references | 3, 4 |
| HumanRequest | clarification/approval, question, concrete action, status, response | 2, 4 |
| RunEvent | task_id, actor_id, event_type, data, created_at, schema_version | All |

## IDs, time and serialization

Generated IDs are UUID hex; registry supplies Agent/human identity, preferably human:user. References use IDs, not display names. created_at uses ISO 8601 UTC offset; presentation may convert to Beijing time. Execution durations use monotonic clocks (current wall-clock total metrics are separately defined).

to_record converts Path→string, tuple→array and enum→value; it does not deserialize/validate external output. Task/Action/ToolResult retain constructor compatibility. Task.status stays string-compatible; new code uses TaskStatus.

## State/scheduling baseline

PENDING → READY → RUNNING → SUCCEEDED/FAILED; human waits use WAITING_HUMAN/WAITING_APPROVAL then RUNNING; failed review NEEDS_REVISION then rerun if budget, else FAILED; cancellation CANCELLED.

Scheduler, not dataclasses, owns transitions. Dependencies reference same-task SubTask.id, not sequence numbers, and require missing/self/cycle/failure checks. parent_subtask_id denotes delegation origin, not an implicit dependency. attempt_count starts 0 and increments at handler start; max_attempts includes the first (baseline default 2); delegation_depth starts 0 with configured limit.

## Conversations and artifacts

- direct exactly 2 members, group at least 2, no duplicates.
- Explicit recipient_ids; empty is not broadcast.
- Router validates sender/recipients and delivers only to targets; dataclasses do not authorize access.
- Suggested kinds text/delegate/accept/reject/help/result. Messages do not reassign tasks without scheduler confirmation.
- Artifact.relative_path is inside the owner's private workspace. Role 2 validates recipients/path and copies artifacts; ID possession is not access to source. Original baseline artifacts were .md/.txt/.py; see current architecture for extensions.

## Approval and verification

clarification may omit Action; approval must contain it. States PENDING/ANSWERED/APPROVED/REJECTED. frozen dataclasses do not recursively freeze dictionaries: persist argument snapshots/digests and recheck before execution, not just request ID. Replies create updated records, not mutate action.arguments.

Optional VerificationResult.score is 0–1; passed is the conclusion, feedback evidence/defects/suggestions. Whole-task subtask_id is empty; node review supplies it. An LLM score cannot override hard failure. The original Action baseline had four tool actions; new tools require parser/dispatch/permission updates together.

## Events and next integration

Suggested original types: task.created, subtask.assigned, message.sent, tool.completed, human.requested/resolved, verification.completed, memory.retrieved, task.completed. data is required JSON without keys; task_id links all activity, schema_version=1.0. Current persisted event names/seq are in [run events](run-events-metrics.md).

Original ownership: role 1 registry/graph/router; role 2 workspace/approval enforcement; role 3 Agent-isolated memory/VerificationResult; role 4 displays/statistics. Update protocol, compatibility tests and teammates together when fields change.
