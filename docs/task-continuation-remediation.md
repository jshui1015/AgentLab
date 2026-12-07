# Natural-language task continuation remediation

## Scope
One conversation retains its verified Task 1 delivery and starts Task 2 from natural language. Workflow status and artifact verification are reported separately. Historical failed runs remain unchanged.

## Implementation map

| Requirement | Implementation | Evidence/checks |
|---|---|---|
| Shared task boundary | `application/task_protocol.py`; `assistant.validate_task` delegates; group extraction calls the same parser. Normalize visible text and local paths, reject invalid ownership instead of silently dropping it. | `test_task_protocol`, `test_feature_entries`, `test_chat_inputs` |
| Durable development context | `group_tasks.launch` stores request_context separately from app controls: request ID, original request, answers, intent, parent/current runs, inherited file hashes. Existing route history and pending questions remain persisted. | `test_conversation_routing`, `test_application_messaging`, `test_continuation_scope_repair` |
| Shared acceptance contract | `runs.execute_scoped` injects the complete requirement definitions with explicit local responsibilities; final verifier checks requirement coverage. | `test_application_runs`, `test_graph_revision` |
| QA repair and recovery | Failed tests without structured implementation defects require diagnosis/retest; accepted repairs have independent bounded budget, before/after source, failure evidence and retest result. Test changes invalidate runtime evidence. Resume now also checks acceptance-contract fingerprint. | `test_qa_repair`, `test_graph_hitl`, `test_review_zero_tests` |
| Final delivery | Existing final package integrity, browser entry/KPI checks and copy-on-upgrade rollback retained. Browser selector defects now have at most two repair attempts with actual browser reruns; fixtures, assertions and expected values cannot change. | `test_browser_test_repair`, `test_feature_entries`, `test_browser_kpi_contract`, `test_app_upgrades` |
| Evidence and regression | Protocol normalization and failed raw responses saved under runs/protocol_*. Regression and real scenario evidence are separate. | `docs/evidence/software-pair-20261207/` |

## Safeguards
- No manual generated application edits or checkpoint status changes during live acceptance.
- QA assertion counts are preserved per qualified test case; constant-only replacement assertions are rejected. Independent semantic review is still required: AST checks alone cannot prove equivalent test strength.
- Runtime binding covers source manifests and sandbox identity. Acceptance fingerprint additionally covers goal, ledger, feature entries and browser contract. Legacy continuations without a fingerprint retain existing runtime-binding checks.
- Browser selector repair preserves the full contract except selector fields. A numerical mismatch cannot be repaired by changing the expected value. Ambiguous cases remain unverified.
- A successful flow is not proof of every possible user behavior. Only configured objective checks are reported as verified.

## Live acceptance
See `evidence/software-pair-20261207/result.json` for actual runs. Task 1 `edd797ce66914338aaaad57a7c59dfaa` passed. Task 2 `851c595fb01b4eb2940784b5a8425add` exposed a browser test contract defect: a single-number assertion selected a multi-number summary. The failure remains recorded; the new selector-repair path is being verified in a new Task 2 run. Do not report the pair as complete until that run and deployment checks pass.

## Dynamic test import isolation
A live QA run exposed importlib SourceFileLoader executing delivered tests in the QA process before collection. The trusted runner now defers that execution and collects/runs the delivered module in its own process. Nine real offline Docker regression cases passed, including dynamic import environment isolation and genuine failed-suite rejection. The earlier live failure and transport IncompleteRead interruption remain recorded; a new original Task 2 submission is in progress.

## Transport recovery
DeepSeek structured requests retry once for incomplete HTTP reads and transient 429/500/502/503/504 responses before parsing any tool action. Authentication and quota errors are not retried. Sixteen provider and transport regression cases passed. Live run 3becfad92b3e4a51b9399dc724fca940 was interrupted by HTTP 503 at the test producer; that failure is retained.

## Final live result
Task 2 `c9be2c72409640b4be855fcee3903ad7` succeeded after automatic rework. Final browser checks and deployment feature verification passed. See `evidence/software-pair-20261207/final-summary.json` and `final-deployment.json`. This establishes one completed same-group pair with failures retained; it does not establish repeated-run stability.
