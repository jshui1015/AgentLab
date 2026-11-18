# Current architecture and implementation boundaries

> English counterpart of [the source document](../docs/architecture.md). Documentation review: 2026-11-18. This translation follows the current source document; implementation, regression results, real acceptance and merge status are separate claims.
> Navigation: [Index](README.md) · [Architecture](architecture.md) · [Custom teams](custom-teams.md) · [Providers](llm-providers.md).

Reviewed 2026-11-18. This describes the working checkout, not proof that all changes are committed, merged or real-model accepted. Start at the [index](README.md).

## Layers and call chain

```mermaid
flowchart TD
    UI["Gradio / CLI"] --> APP["Application services"]
    APP --> PERSONAL["Personal chat"]
    APP --> GROUP["Team chat: roster, messages and linked child runs"]
    APP --> JSON["Saved task JSON"]
    PERSONAL --> DIRECT["Answer, clarify or run controlled web research"]
    PERSONAL --> START["start_run: task config and frozen inputs"]
    GROUP --> START
    GROUP <-->|"Match earlier delivery for a follow-up"| DELIVERY["Verified deliverables"]
    JSON --> START
    START --> PLAN["Short plan or model plan, validated before execution"]
    PLAN --> SCHED["Dependency scheduler and message router"]
    SCHED --> AGENT["Agent handler: role, identity, assigned tools"]
    AGENT --> MODEL["DeepSeek or HKGAI"]
    AGENT --> EXEC["ToolExecutor and permission checks"]
    EXEC --> ADAPTERS["Scoped files, web and Git"]
    EXEC --> DOCKER["Isolated workspace and Docker snapshot"]
    AGENT -->|"Clarification"| HITL["Human requests and execution records: approval.sqlite"]
    EXEC -->|"Approval required"| HITL
    HITL -->|"Save decision through UI or CLI"| APP
    SCHED <-->|"Save / restore"| CP["checkpoint.sqlite: state, continuations, events, timing"]
    SCHED --> QA["Independent verification"]
    QA -->|"Bounded revision"| SCHED
    QA -->|"Pass"| DELIVERY
    SCHED --> REPORT["Run report and metrics"]
    SCHED <-->|"Retrieve before work, record at terminal outcomes"| MEM["GraphMemory and actor-scoped SQLite storage"]
```

| Directory | Responsibilities |
| --- | --- |
| src/application/ | assistant/chat/research dialogue and research; inputs/uploads grants/snapshots; runs lifecycle; scenarios/group_tasks teams and linked tasks; human_requests/messaging/workspace human interaction/read-only views |
| src/cli/ | app.py command registration/arguments/presentation; direct application calls, no Python subprocess for Graph reuse |
| src/ui/ | Gradio sessions, team settings, uploads, live progress, approvals and previews |
| src/orchestration/ | Tasks, structured planning, registry, visibility, negotiation/delegation, DAG scheduling, tool loops, checkpoints/events/memory adapter |
| src/agents/, src/llm/ | Agent protocol, JSON actions, provider clients, scripted test models |
| src/tools/ | Dispatch, workspace/network hard limits, sensitive-action approval, one-time grants |
| src/sandbox/ | Workspaces, dependencies, code review, read-only snapshots, Docker/output collection |
| src/hitl/ | Clarification, approvals, durable action execution records |
| src/evaluation/ | Independent Verifier, validators, report checks |
| src/memory/ | Actor-scoped SQLite experience persistence and retrieval, compatible with retrieve_memory/record_experience; connected to Graph planning, execution, verification, and recovery. See [memory backend](role3-memory.md). |

## Three entrances, one execution chain

1. Personal chat parses answer/research/task/clarify. Stable facts answer directly; current information uses controlled research; concrete deliverables/operations become tasks.
2. JSON tasks load through start_run into the same Graph.
3. Custom groups persist teams/conversations; group_tasks turns messages into linked child runs through start_run(..., scenario_roles=...). A persistent group can host multiple runs, not one forever-running Graph.

## Identity and execution role

id identifies the member for assignment/messages/execution; title/prompt express business responsibilities; role selects an existing handler. Multiple coders retain separate contexts/grants/workspaces. See [custom teams](custom-teams.md).

JSON: **3–9 Agents, excluding the human**, exactly one supervisor/verifier, at least one coder; researcher optional. Course Markdown matches existing rosters, not arbitrary Markdown. Every non-supervisor member must appear in the initial plan, so 3–9 members require 2–8 initial execution nodes. Delegation can add bounded child nodes. Node count is not parallelism; the eight-node planning bound is not an arbitrary-scale guarantee.

### Runtime roles

| Role | Responsibility and output |
|---|---|
| `supervisor` | Coordinates the team, plans or proposes task assignments, and handles delegation. The scheduler validates the plan and enforces runtime limits. |
| `researcher` | Analyzes requirements, compares approaches, and recommends interfaces or checks. It returns findings in `feedback` for dependent nodes. The built-in role has no web or file tools. |
| `coder` | Runs authorized tools and produces declared files such as code, reports, or source logs. A reporter can use this runtime role with web permissions. |
| `verifier` | Independently checks deliverables against acceptance criteria. It runs tests where required and returns a verdict or feedback that can trigger rework. |

Custom team roles retain their own identity, instructions, and tool permissions. Their runtime role selects the execution path.

## Planning/execution

- New chat short paths require planning.scope=single_coder, no extra roles/stage dependencies/separate deliveries/external research, and existing Python/artifact/permission limits. Then use Coder → independent Verifier.
- Explicit collaboration wins; uncertain/custom teams use model planning. Legacy JSON without planning retains compatibility.
- Validate graph, required roles/direct dependencies and artifact ownership before execution. Return concrete errors for one repair; still-invalid plans start no nodes.
- Parallelize only independent isolated nodes; workers are not team size.
- Coder and Verifier use controlled execution. A finish declaration is not final success. Downstream reads authorized/declared handoff artifacts only.

## Deliverables and requirement tracking

MAX_ARTIFACT_FILES=64 is distinct from the upload limit of 8. Declare .py/.md/.txt/.html and controlled static assets, not directories; artifact_paths/file policy determines exact support. Runtime databases/JSON/CSV are execution requirements, not arbitrary declared deliverable files.

Tasks may preserve original requests, human clarification and a structured requirement ledger. Planning/verification trace critical requirements; context compaction must not remove delivery constraints. Checks exist in requirements/delivery_language/evaluation; implementation is not proof of current full regression acceptance.

## Human waits and recovery

WAITING_HUMAN is clarification; WAITING_APPROVAL is sensitive/Python-risk/one-time fetch access. CLI decisions only save, then resume; UI may chain both.

Approval binds target/arguments/identity/attempt/phase; Python also binds mounted manifest/environment. Changes invalidate old approval. Hard boundaries (escaped paths, forbidden networks) cannot be approved away. Execution records prevent ordinary duplicates; uncertain state becomes UNKNOWN, not replay.

Default AGENTLAB_PYTHON_APPROVAL=risk requests approval on review findings; non-risk (prefer explicit all) requests every execution. Both run controlled snapshots, not a blanket safety certification.

Resume retains plan/mode/budget/continuation and attempt. New checkpoints bind provider; mismatch refuses silent switching, legacy missing provider means HKGAI.

## Working context and cross-task memory

- **Working memory** keeps the current goal, plan, inputs, upstream outputs, and pending requests. Checkpoints preserve the graph state, events, and continuations.
- **Episodic memory** stores the source run, subtask, attempt, result, and verification scope in SQLite.
- **Experience memory** summarizes tool actions and verification feedback. An invalidated attempt retains the concrete feedback that triggered rework.
- **Retrievable memory** matches relevant experience using the goal and acceptance criteria, scoped to the actor ID and execution role. Dynamic planning, execution, and verification retrieve their own context. Human waits defer terminal writes. Resume preserves the memory mode, database, and deduplication state.

Chat-generated tasks enable memory by default. Saved JSON uses its declared mode and defaults to off when omitted. Benchmarks explicitly select on or off. See the [memory implementation](role3-memory.md) and [test results summary](test-results-summary.md).

## Files, storage and metrics

Uploads: UTF-8 .txt/.md, up to 8 files, 1 MiB each/4 MiB total. Program-confirmed path/upload grants cannot be expanded by the model. Freeze before launch; resume does not depend on originals. Workspace separates inputs/drafts/pending/verified outputs.

checkpoint.sqlite atomically saves nodes/continuations/run_events/timing; approval.sqlite stores requests/executions; graph.json is a report, not the only recovery source. Groups have their own checkpoints; do not confuse group ID with task run ID.

Completion = successful/(successful+failed+cancelled); exclude waits, None for zero denominator. Attempts come from attempt_count; revisions from revisions. Total includes waiting/downtime; active sums process work; human wait ends at resolved_at. Missing historical timing displays N/A.

## Evidence/release boundaries

Real HKGAI collaboration/short-path/approval/recovery evidence is in docs/evidence/, limited to its tasks/settings/version. DeepSeek shared wiring/text-vs-JSON has regressions and archived real group-task/Docker QA evidence; those runs do not establish a full rerun on the present checkout. Chat-launched Graph tasks enable private memory by default. Checkpoints retain working context, while SQLite records historical outcomes and reusable lessons by actor ID and role. Real-model runs demonstrate cross-task retrieval and reuse. The paired experiments have not established consistent speed gains. See the [test results summary](test-results-summary.md). This documentation update does not claim browser, full-regression or every team-size acceptance. Record task set/dependencies/model/environment per run.
