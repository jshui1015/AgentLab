# Conversation interaction changes

Branch: `conversation-interaction`. The conversation service is shared by default chat and custom-team chat, and therefore by CLI and Gradio.

## Persistent state

`runs/conversation-state.sqlite` is independent of Graph leases. It stores original goals, source-linked requirements, delegated decisions, proposed designs, pending questions, current runs/deliveries and queued changes. Optimistic versions prevent silent lost updates. Exact quoted user facts are checked before storage; model text cannot grant tool permissions. Existing conversations migrate lazily from their pending request or recorded run. Historical records without message IDs are labeled as legacy sources.

The inbox records received, interpreted, queued, applied and rejected processing states. A claimed message cannot be interpreted twice; concurrent duplicate submissions are rejected before another task starts. Applied means the request was processed; its recorded run status still determines whether execution or validation succeeded.

## Routing and execution

`conversation_service.py` owns semantic routing. `app_controls.py` retains a compatibility facade and deployment operations. Production routing distinguishes discussion, ordinary answers, research/new work, continuation, progress, queued changes, pause, resume and clarification. Group fallback routing remains for mock/legacy providers; it is not an additional live-model classification stage.

Discussion preserves a proposal without starting Graph. Explicit confirmation combines the original goal, discussion and latest user authorization. Progress reads actual runtime state. Ordinary questions do not replace the development goal. Short replies resolve a stored question. Continuations read only authorized, verified artifact snapshots and create a newly verified version.

Routine reversible details use defaults. Clarification is reserved for indispensable information, ambiguous targets, material behavior choices or user-requested confirmation. Invalid protocol responses have bounded retries and raw evidence under `runs/protocol_failures/conversation_routes/`.

## Changes while execution is running

Gradio accepts concurrent messages. Default chat allocates its identity before starting the worker and releases the transcript lease during model/tool work; metadata updates preserve other completed turns.

A progress question can complete while Graph continues. A feature change is durably queued. For safety, this implementation applies queued changes **after the current version passes verification**, as a continuation from that verified snapshot. It does not rewrite an executing DAG or inherit an unverified partial workspace. The new version receives independent verification; the old version's result does not certify changed files. This is a deliberate narrower implementation of the proposed mid-run replanning design.

Pause is cooperative at node/tool boundaries. An in-flight request may finish before pausing. Resume requires a safe checkpoint and cannot bypass outstanding approval/clarification requests. Pause/resume events and waiting time persist. Application stop/start remains distinct from task pause/resume.

## Validation and evidence

`tests/test_conversation_state.py`, `test_conversation_service.py`, `test_conversation_updates.py`, and `test_conversation_recovery.py` cover exact-source state, version conflicts, duplicate claims, context preservation, concurrent chat turns, safe pause and recovery, and ownership/approval guards.

`docs/evidence/conversation-regression-final-20261208.json` records the regression command and actual results (245 tests, 238 passed, 7 skipped in the final recorded run). Real configured DeepSeek experiments are retained separately:

- `conversation-live-20261208.json`: software and analysis runs; the first document case did not start Graph.
- `conversation-document-retry-20261208.json`: corrected fresh document discussion-to-delivery run.
- `conversation-inflight-20261208.json` and `conversation-inflight-retry-20261208.json`: failed interaction attempts, retained.
- `conversation-inflight-final-20261208.json`: progress reply and queued document update with revised content. Its test helper overwrote the field named original_run_id on each callback; do not interpret that field as reliable parent provenance.
- `conversation-pause-live-20261208.json`: paused successfully, but final QA formatting failed after resume.
- `conversation-pause-retry-20261208.json`: paused and resumed to success.

These are examples, not evidence of a stable percentage improvement. Wrong-target and repeated-question rates require externally labeled multi-turn trials. Routing latency/model-call counts and inbox statuses are available through `ConversationStore.metrics()`; no semantic accuracy rate is fabricated from model self-report.

## Remaining boundaries

Arbitrary live DAG editing, selective in-place node invalidation for new requirements, and automatic resolution of concurrent conflicting edits are not implemented. Conflicting conversation versions fail safely instead of silently applying a stale decision. Browser acceptance must be reported separately from the recorded API and callback tests. No permission or sandbox rule is relaxed by this change.


Latest validation: `conversation-labeled-routing-20261208.json` contains 8 fixed, externally labeled real-model routing cases (8 passed, 0 wrong targets and 0 unnecessary clarifications in this small set). `conversation-verdict-retest-20261208.json` records the successful fresh task after the verifier metadata fix. The browser first exposed the extra `files` verdict field in failed run `f4ee13264a3f47b38b54cdb6dec2e07a`; that record remains unchanged.

## Browser recovery test on 8 December

`conversation-browser-20261208.json` records the real Gradio/DeepSeek conversation, including its failures. Original run `b83050c35a2b4718ab008bb37d6a4a99` completed. A concurrent progress question returned actual node status and did not reorder completed turns. The browser exposed a terminal-run queue bug: classification completed after the worker, leaving an update queued with no consumer. Routing now rechecks runtime state and converts updates on successful terminal runs into continuations.

The first recovered update (`86e2c52a62884925bc5c08f15fa76288`) exhausted its action budget after repeated failed word-count checks. A short retry then exposed loss of the stored change. Failed/clarification change outcomes are now retryable, and their original requirements are merged into the next continuation. Retry outcomes append audit events instead of erasing earlier failures. Run `c8ddfbf0e22d4b2ea41ab8a537528719` passed implementation and independent verification. External inspection confirms all seven original sections and a new troubleshooting checklist. Its visible text has 286 whitespace-delimited words after removing Markdown heading/checklist markers. The QA model's claim of exactly 400 words is not used as independent arithmetic evidence.

A further natural continuation started from the correct verified parent, but run `2259b06e7e34498d807fb824dfd450dc` stopped on **DeepSeek HTTP 402: insufficient balance**. Its UI correctly stated that verification had not passed and the previous verified delivery was preserved. This final additional test is incomplete, not a success. Paid calls stopped after this error.

New unrelated requests now archive prior requirement sources and clear old proposals/discussion facts. Only successful runtime results can advance the current verified delivery. Failed replies no longer announce that an update completed. Local regression was also run with the host Git injection disabled (`GIT_CONFIG_COUNT=0`); the earlier environment-only failures are retained separately.

## Real tests after balance restoration

On 8 December, the existing browser chat received only “Please retry the last update now.” Run `d32b860fce55481eab85bae3468dec67` successfully inherited verified parent `c8ddfbf0e22d4b2ea41ab8a537528719`, completed implementation and independent verification, and displayed success plus the updated preview in Gradio. External inspection confirmed all previous headings were retained and a Post-Event Follow-Up Checklist was added; visible text is 336 words using the documented Markdown-marker removal method, below the original 400-word limit. The HTTP 402 run remains in history.

A further real discussion → refinement without execution → authorized execution sequence produced `sales_report.md` in run `b21fb298b99949b6a5dcf110a26b7421`. Direct inspection confirmed regional totals 300/350, monthly totals 320/330, grand total 650 and overall growth 3.13%. Evidence: `conversation-after-recharge-20261208.json` and `conversation-analysis-after-recharge-20261208.json`. No generated deliverable or run status was manually edited. These successes resolve the balance-blocked retest, not the remaining architectural boundaries described above.

## Conversation contract progress, 2026-12-08

Added source-linked requirement operations, bounded mixed acts and runtime-grounded result presentation. Regression: 79 passed, 1 skipped. Live software, document and analysis executions succeeded. Browser web run d004d7fd880b4ca1af3cc8b3c9bbca13 failed the final evidence gate; deployment and continuation validation remain incomplete. See docs/evidence/conversation-contract-progress-20261208.json. This is not a complete acceptance claim.

Follow-up: matching runtime browser evidence can resolve navigation defects. A static index is treated as a home alias only when HTTP bodies match. Explicit visible content remains required independently of the feature display label. Refresh reuses the result presenter. Web run 0734d6b8409843c1aee08d962d1708cc deployed successfully; continuation exposed heading-label coupling, now patched but not browser-retested because the approval service usage quota blocked the new test origin. Complete acceptance remains pending. See the latest regression evidence JSON.


Latest end-to-end acceptance: real DeepSeek through a fresh Gradio chat completed page creation, progress inquiry, same-chat continuation and automatic upgrade. Runs 8741bf9f824e4674b03a0d61b6279783 and f93fbf96d466491986cf53f1a6a54abb succeeded. Direct browser inspection confirmed the added note; artifact comparison confirmed unchanged heading and agenda. Restarting the UI and reopening the chat confirmed folded details and no duplicate file card or exposed raw diagnostics. The updated instance is running; the old instance stopped after upgrade. Evidence: docs/evidence/conversation-browser-final-20261208.json. Latest targeted regression: 68 passed, 1 skipped. This is one paired acceptance case, not a broad reliability claim.
