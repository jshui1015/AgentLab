# Natural-language application control — 2026-12-06

Keyword gates before semantic classification have been removed. Clear common commands keep a fast path; other natural-language requests use recent conversation, cached application state and active task context. The configured DeepSeek/HKGAI returns only validated action/target fields. Foreign or ambiguous targets prompt clarification rather than creating a task. Questions, quotations and feature requests continue through ordinary routing.

Operations stay bound to the conversation delivery; the model cannot supply commands, URLs or run IDs. Invalid JSON/enums get one bounded correction and otherwise fail without an operation. Duplicate message IDs reuse persisted replies without another classification or operation. Queued/uncreated task placeholders cannot replace a successful application delivery. Chat cancellation of Graph tasks remains unsupported and is reported honestly.

Final real DeepSeek Flash classification: 12/12 cases passed. Deployment operations were not executed against the user application; mocked integration tests cover dispatch, persistence and idempotency. Related regression: 116 passed, 4 skipped (120 run). Earlier failures and corrections are retained. Evidence: docs/evidence/semantic-app-controls-20261206/final-bounded/.

Use scripts/check_semantic_app_controls.py to rerun classification with a real configured API. A previously running Gradio process must restart to load the changed Python code.
