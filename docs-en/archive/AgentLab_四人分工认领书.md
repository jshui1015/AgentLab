# AgentLab multi-Agent project ownership agreement

> English counterpart of [the source document](../../docs/archive/AgentLab_四人分工认领书.md). Documentation review: 2026-11-18. Archived phase record (2026-11-18): original scope, figures and conclusions retained. Historical record / phase baseline: original scope, test counts and conclusions are retained. They are not claims about the current feature limits or latest acceptance results.
> Navigation: [Index](../README.md) · [Architecture](../architecture.md) · [Custom teams](../custom-teams.md) · [Providers](../llm-providers.md).

NLP final project, four contributors and delivery responsibilities. Project period: **2026-11-06 to 2026-11-20**; dates below are proposed team milestones.

The base had real HKGAI decomposition, file handoff, Docker execution and independent verification. This agreement assigns remaining work. Each person owns one contributor role, implementation/evidence/report section; role 4 coordinates formal evaluation, demonstrations and final delivery. These are contributor assignments, not a fixed Agent roster.

## Claim a role

| Role | Main responsibility/milestone | Owner |
| --- | --- | --- |
| 1 | Scheduler, CLI, run metrics; integrated entry Nov 13, integration Nov 17 | __________ |
| 2 | Tools, sandbox, human approval APIs Nov 13, safety integration Nov 17 | __________ |
| 3 | Agent memory/evolution module Nov 13, control experiment Nov 17 | __________ |
| 4 | Formal evaluation plan Nov 17, tests around Nov 19, final submission Nov 20 | __________ |

## Common delivery rules

- Handoff runnable code/reproducible evaluation assets, commands, configuration and Git commit.
- Historical shared validation provider: HKGAI. Record version/task/run/result/errors; remove keys/private chats before sharing. Current provider choice is separate.
- Each author supplies their report section, evidence and limitations; role 4 edits, everyone verifies facts/data.
- Role 4 organizes week-13 presentation preparation; everyone supplies a demo and technical Q&A, with final materials following course rules.

## Sequence

Use [integration specification v1](AgentLab_联调接口规范_v1.md): human interaction/recovery, artifacts/access, execution, memory, events/metrics.

Nov 6–8: inspect implementation and integration points. Nov 9–13: parallel implementation; role 4 drafts cases/scripts. Nov 14–17: integration/trials/final evaluation plan. Nov 18–19: formal tests, evidence and rehearsal. Nov 20: joint review/submission.

## Role 1 — scheduling, CLI and metrics

### Milestones
- Nov 8: review clarification/approval/recovery/memory hooks and event/statistic gaps.
- Nov 13: integration-ready CLI and metric examples.
- Nov 17: artifact/rework/checkpoint/CLI integration with evidence.
- Nov 19: report section, run instructions and demonstration.

### Work/deliverables

Integrate node artifacts, verification/rework and safe recovery, including invalidated results and duplicates. Provide direct/group CLI messaging, clarification, approve/reject; consume role-2 decisions to pause/resume. Define task/node completion, timing/revisions, denominator/cancellation/recovery deduplication.

Deliver CLI/scheduler code, usage/metric tables, reproducible rework/recovery/human cases and output samples. Report covers graph/interaction/checkpoints/metrics. Done means human workflows work, private messages remain authorized, downstream gets new artifacts after rework, completed work/statistics do not duplicate. Integrate role-2 APIs/role-3 memory and hand commands/events/v1 samples to role 4.

## Role 2 — tools, sandbox and human approvals

### Milestones
- Nov 8: review isolation/artifact access/approval/execution integration.
- Nov 13: workspace/file controls, search/Git and approval APIs.
- Nov 17: safety integration, unauthorized/pending/rejected/changed-argument cases.
- Nov 19: report, interfaces and evidence.

### Work/deliverables

Private workspaces/artifact access, search, commit/push; durable clarification/approval bound to actual arguments and checked before execution. Cover denied access/pending/rejection/changed approval/recovery.

Deliver tools/sandbox/approval implementation, configuration/permissions, positive/negative cases, auditable records and CLI API instructions. Report covers capabilities/isolation/HITL/safety. Done means forbidden access fails and pending/rejected/stale controlled actions do not execute. Give role 1 query/answer/decide interfaces and role 4 safety cases.

## Role 3 — Agent memory and evolution

### Milestones
- Nov 8: review retrieval/writes/identity isolation/deduplication hooks.
- Nov 13: storage/retrieval/reuse integrated with review/rework feedback; agree experiment settings with role 4.
- Nov 17: memory on/off comparison and evidence.
- Nov 19: report/config/reproduction.

### Work/deliverables

Store/retrieve/reuse experience by Agent, integrate independent-review/rework feedback. Compare on/off with identical model/tasks/budgets. Report success/revisions/time and evidence memories were retrieved/used.

Deliver module/APIs/run-cleanup instructions, experiment settings/records/results/limitations. Report covers design/reuse/method/results. Done means cross-task reuse without identity leakage and reproducible traceable experiments. Give role 1 v1 APIs/events and role 4 comparison assets.

## Role 4 — formal evaluation, demonstration and delivery

### Milestones
- Nov 13: v1 result tables and candidate tests/demo scripts.
- Nov 17: integration trials, final task set/pass criteria/evidence format/version.
- Nov 19: real HKGAI formal tests, edited report and demo.
- Nov 20: team review/final submission.

### Work/deliverables

Cover normal collaboration, reject/help/delegate/budget/failure plus rework/recovery/approval/memory. Organize real tests, successes/failures/metrics/redacted evidence, distinguishing directed branch tests from open-task performance. Edit architecture/evaluation report, scripts/checklist/contributions and presentation.

Deliver formal tests/commands/results/evidence index, final report/scripts/slides/submission checklist. Done means teammates can reproduce, metrics trace to runs and demos follow scripts. Consume role-1 CLI/metrics, role-2 safety cases and role-3 memory results; each author checks their technical content.
