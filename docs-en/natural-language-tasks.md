# Starting new tasks in natural language

> English counterpart of [the source document](natural-language-tasks.md). Documentation review: 2026-11-18. This translation follows the current source document; implementation, regression results, real acceptance and merge status are separate claims.
> Navigation: [Index](../docs/README.md) · [Architecture](architecture.md) · [Custom teams](custom-teams.md) · [Providers](llm-providers.md).

Intent parsing extracts planning constraints; code confirms input grants and saves task configuration. Models can assign only authorized inputs.

Enter a goal directly, without JSON or /run:

```bash
python -m src.cli.app chat
```

Original-language examples request a min-heap or a Markdown binary-search explanation:

```text
你：帮我实现一个最小堆
你：创建一份 Markdown 文档，介绍二分查找并给出示例
```

Supervisor separates stable answers, live research, essential clarification and concrete creation tasks. Python tasks default to standard-library implementation, real tests and independent verification. The terminal waits synchronously; another terminal may query the run ID.

## Execution

assistant.py owns planning/validation/configuration/start/result feedback; CLI handles input/display only.
1. Read recent context; the selected provider returns answer/research/clarify/task.
2. Strictly validate intent/configuration; allow one format repair before execution.
3. Model inputs={} is a placeholder; code injects frozen authorized sources. validator=agent. Declare 1–64 safe artifact paths (MAX_ARTIFACT_FILES=64): .py/.md/.txt/.html and restricted static assets, checked by artifact_paths. Reject escapes, absolute/drive paths, duplicates, reserved directories and file/directory conflicts.
4. Exclusively create tasks/generated/<random-ID>.json, retaining the original request. Generated configs are Git-ignored.
5. Call start_run directly. Show/persist run ID before execution; use existing isolation/verification.
6. Return actual state/ID/config path/output directory/failure summary. List deliverables only after acceptance. Save the summary as the assistant turn for follow-ups.

Answers/clarifications create no task config and do not call the executor. Record failures honestly; plans/model prose are not execution success.

## Recovery and failures

--session-id restores chat. pending_task separately stores original request, config path and allocated run ID. After interruption before execution/reply persistence completes, the next message reports the previous run's last state rather than starting again.

Resume tasks via src.cli.app resume --run-id, subject to safe checkpoints. Chat recovery is not arbitrary action-level recovery; process failure windows cannot guarantee exactly-once external effects. The natural-language entry mainly creates isolated artifacts; existing external-write tools remain approved.

## Initial scope

New Python and Markdown/TXT tasks; explicit project TXT/MD input grants and snapshots ([inputs](chat-inputs.md)). No arbitrary local reads/repository mutation or reuse of an old workspace for push. Real-time Q&A searches; researched deliveries use Coder-produced source artifacts ([research](chat-research.md)).

The original personal-chat path does not directly edit a previous workspace; request a new independent version. Group follow-ups have a separate explicit verified-artifact continuation path described in [run messaging](run-messaging.md). Graph approvals do not give models approval authority. Existing Git task JSON may be launched with /run and still needs human decisions.

Explicit /run retains its history behavior; automatic natural-language tasks save summaries. Model intent/planning can be wrong or rejected; actual execution/verification decides success.

## Tests

```bash
python -m unittest discover -s tests -p test_assistant.py -v
python -m unittest discover -s tests -v
```

Substituted models cover routing, validation, result retention, failures, interrupted-start deduplication and real scheduler/SQLite publishing.

## Historical real HKGAI verification

The user explicitly requested a new hello.md containing only “# Hello AgentLab”, with execution/verification rather than an example, without /run.

- Session 91b1432c42ab42b180cbe83e33b2e632.
- Generated tasks/generated/8304027a3679435dbd158e134a167768.json.
- Run 55ed73e7e36c4306961580b198794ce7: Researcher/Coder/Verifier all succeeded, zero revisions, approximately 78.04 seconds excluding chat planning.
- Published hello.md contained that heading and newline.
- Follow-up asking state/location without restarting correctly returned SUCCEEDED and path without another execution.

Real teacher gateway; cost/tokens not collected. Document work required no Python; this was not a real natural-language heap/Docker acceptance. Historical full regression: 174 passed, not a current-checkout claim.
