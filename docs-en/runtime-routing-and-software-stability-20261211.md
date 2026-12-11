# Conversation Routing Fixes and Software Continuation Stability (2026-12-11)

This report documents the fixes and live DeepSeek verification completed between 2026-12-10 and 2026-12-11 for issues surfaced during Mid_Test reruns across routing, memory retrieval, planning, defect-ledger resolution, and browser acceptance.

## 1. Verified Changes

### 1.1 Conversation Routing and Group Recovery
- **Contradictory clarification-reply routing** (`src/application/conversation_service.py`): When a pending clarification exists and the classifier returns both `answers_pending=true` and `kind='answer'` (with `execution_authorization` in `{'not_requested', 'allowed'}`, never overriding `'deferred'`), normalize to `kind='new'` and `execution_authorization='allowed'` so clarification answers launch the task graph instead of being treated as standalone Q&A.
- **Route failure reporting** (`src/application/group_tasks.py`, `src/application/assistant.py`, `src/ui/gradio_app.py`): Transport or provider exceptions during routing are no longer misclassified as `APP_CONTROL` ("I could not determine the app operation"). Group chat returns `status='ROUTE_UNAVAILABLE'` with the underlying error without persisting to chat history so the message can be retried; Gradio raises `gr.Error` to surface it; single-chat assistant replies with the underlying error directly.
- **Group failed-run resume target** (`src/application/group_tasks.py`): Retrying a failed follow-up run (such as Task 2 after a succeeded Task 1) now passes `route.get('target_run')` to `immediate_reply` rather than falling back to the earlier succeeded `current_app`, and returns the linked recovery run's actual `run_id` and `status`.

### 1.2 Software Continuation Stability
- **Outcome-tiered memory ranking and guardrails** (`src/memory/store.py`, `src/orchestration/graph_memory.py`): `retrieve_memory` ranks `SUCCEEDED+final > SUCCEEDED > FAILED/CANCELLED > INVALIDATED`, and `memory_scope` explicitly forbids copying task-specific metric formulas, examples, or conventions from `[INVALIDATED]` or `[FAILED]` memories into code, docstrings, or tests.
- **Co-located implementation + self-tests and follow-up schema migration guidance** (`src/application/runs.py`):
  - For Python application/library deliverables (including follow-up extensions), planning instructs the implementation actor to declare a consolidated `test_app.py` inside the same implementation node so defects are caught with `run_python` and fixed within the same attempt.
  - For follow-up tasks aggregating historical events or state transitions (such as cancellations), planning requires inspecting `previous/` schema and write paths and including explicit migration and state-preserving write-path updates (such as soft-delete `status` columns) in acceptance criteria.
  - Coder revision evidence includes `code_revision_guidance` requiring fixes to actual executable logic rather than rewording docstrings.
- **Document-vs-source defect ledger resolution** (`src/orchestration/defect_ledger.py`): When an `independent_document_review` defect cites both a document output (`.md`/`.txt`) and upstream source inputs (e.g., `models.py`), updating the upstream source input to match the document and passing a fresh independent document review resolves the defect (`RESOLVED`), while preserving runtime test requirements for pure code defects and named test commands.
- **Browser acceptance tie-breaker rule** (`src/evaluation/browser_contract.py`): Before asserting a single unique argmax/argmin label via `assert_text`, browser contracts must either create strictly distinct fixture counts without ties or avoid asserting one arbitrary label among tied items.

## 2. Automated Tests
- Added `tests/test_route_contradiction.py` and behavioral tests in `tests/test_route_unavailable.py`.
- Added upstream-source-fix regression test in `tests/test_document_repair.py`.
- Passing targeted suites:
  - `test_memory` + `test_memory_benchmark` + `test_memory_runtime`: 46/46 passed.
  - `test_application_runs` + `test_document_repair` + `test_route_unavailable` + `test_route_contradiction`: 33/33 passed.
  - `test_document_repair` + `test_defect_retests` + `test_browser_defect_retest` + `test_runtime_reliability`: 30/30 passed.
  - `test_*browser*.py`: 31 passed, 8 skipped, 0 failed.

## 3. Live DeepSeek Verification (All 6/6 Mid_Test Tasks Passed)

| Scenario & Task | Run ID | Status | Succeeded / Total Nodes | Revisions | Active Time | Evidence |
|---|---|---|---:|---:|---:|---|
| Fund Task 1: Investment Proposal | `deba0ccbd3b9438d89143316268e86dc` | **SUCCEEDED** | 3 / 3 | 0 | 65.42 s | `docs/evidence/fund-rerun-20261211-net.json` |
| Fund Task 2: Semiconductor HTML Slides | `52d22d85ad2842ae83a2a1b40cfee5fc` | **SUCCEEDED** | 4 / 4 | 1 | 211.48 s | `docs/evidence/fund-rerun-20261211-net.json` |
| Software Task 1: Room Booking System | `acdcd6befc22409d809e7a0f25a7767e` | **SUCCEEDED** | 3 / 3 | 0 | 147.42 s | `docs/evidence/software-rerun-20261211-v6.json` |
| Software Task 2: Room Usage Dashboard | `25cebbec21a84985a81ea92385e718f1` | **SUCCEEDED** | 3 / 3 | 1 | 281.57 s | `docs/evidence/software-rerun-20261211-v6.json` |
| Newsroom Task 1: Campus AI News Report | `4fdc29d03be441ccb6581f66f4251e81` | **SUCCEEDED** | 5 / 5 | 0 | 68.62 s | `docs/evidence/newsroom-rerun-20261211-net.json` |
| Newsroom Task 2: AI-Detector Fact-Check | `6bc8920467c5437d8597d52812bedddd` | **SUCCEEDED** | 3 / 3 | 0 | 82.44 s | `docs/evidence/newsroom-rerun-20261211-net.json` |

### Independent Checks & Boundaries
- **Fund Task 2 browser check**: Playwright + local Microsoft Edge (1280×720) verified 15 slides (`1 / 15` to `15 / 15`) with ArrowRight/ArrowLeft/Space/PageDown/PageUp, boundary clamping, 0 JS/console errors, and 0 overflow (on-screen Previous/Next buttons confirmed present without click testing; clarification scope was chosen by the assistant; factual claims were not separately audited).
- **Software deployment & upgrade**: Both Task 1 and Task 2 completed automated Docker deployment and feature-entry browser verification, with Task 2 performing an in-place volume-migrated upgrade (`ACTIVATED`) and stopping the prior container.
- **Newsroom**: Both tasks completed with 0 revisions (5/5 and 3/3 nodes); factual accuracy relies on independent fact-check nodes and was not separately manually audited.
