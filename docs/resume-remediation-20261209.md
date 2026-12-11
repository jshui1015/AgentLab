# Natural-language recovery implementation and acceptance

## Verified changes

Shared semantic routing receives execution status, checkpoint eligibility and pending human requests. Resume is distinct from requirement changes. Runtime rechecks status and approval before execution. Recovery operation claims and outcomes persist in SQLite. New failed-run attempts preserve the old run and verified parent; an automatic-attempt limit applies. Exact requirement acts in a resume message are saved separately. Recovery completion uses the delivery presenter and deployment entry. Static nested index detection and landing redirects are supported; continuation planning preserves application-relative paths.

## Tests

Intermediate regression batch: 80 tests, 76 passed, 4 skipped. Separate live semantic routing: 6 cases passed (controlled runtime fixtures, real DeepSeek). These are not equivalent to full end-to-end coverage.

## Real chat and browser evidence

- Initial planning-stage failure preserved: resume-chat-live-20261209.json.
- Fixed planning-stage continuation: run 51c2c0ab3dbc43d68b0c590f8b352802.
- Natural-language pause and same-run resume: abd6fcb85e254f7185341b72d4243608. Final browser acceptance failed; retained.
- Failed retry 91e87d764191463790eeee05381f971c exposed nested landing navigation; retained.
- Successful normal-chat retry: ad328569ef1546b8b9cb8aba0e487a92, deployed and visually checked at http://127.0.0.1:44627/index.html.
- Separate-process pause/resume and upgrade: 721c590879134f73bdee74dbeab8c761, WAITING_HUMAN to SUCCEEDED on the same run. Deployment at http://127.0.0.1:46147/index.html. Browser confirmed title, both agenda entries, previous accessibility footer and new organizer contact footer. Screenshot: evidence/resume-browser-20261209.jpg.

No generated business code or Graph status was manually patched for these successful runs. All execution requests used AssistantSession.reply, the shared normal-chat application entry. Browser inspection used Microsoft Edge. No direct resume_run invocation was used by the live acceptance scripts.

## Final regression and controlled acceptance

Final combined regression: 104 tests, 100 passed, 4 skipped. Additional opt-in real Docker tests: 2 passed in 55.03 seconds (upgrade/data rollback and idle connections). Earlier application-run failures under restricted filesystem/Git environment were rerun in the authorized workspace environment; all 18 application-run tests passed. Skipped checks are not counted as passed.

Controlled approval fixture: actual task 8068849fe2554c0bbc4607987b3683ba was paused through chat. A clearly labeled approval request was injected using the actual HITL service. Chat continue while pending did not resume it. The normal approval API approved the request, then a natural chat request resumed the same run to SUCCEEDED with a deployed entry. This proves gate handling, not an organically triggered tool approval. Race ordering is covered by regression tests, not a claim of repeated live concurrency stress testing.

## Sixteen requested scenarios

| Scenario | Evidence |
|---|---|
| Same-run pause/resume | Real runs abd6fcb8 (retained later failure) and 721c5908 (success) |
| Pending approval cannot be bypassed | Controlled real task 8068849f plus recovery tests |
| Already resumed approval does not dispatch again | Resume state regression and approval-callback-wins-race test |
| Progress does not start a task | Shared routing and timeline regressions; real semantic routing |
| Failed retry preserves goal/parent | Real ad328569 success after retained failures |
| Completed task drains changes once | Finished-task saved-change integration regression |
| Completed without work does not create work | Completed resume regression |
| Resume plus requirement acts | Separate durable requirement queue, real semantic routing; historical mixed retry exposed duplicate queue defect and was retained |
| Restart preserves operations/budgets | Real separate-process 721c5908; persistent claim/store reopen tests |
| Ambiguous target preserves change | Focus correction and conversation-state tests; earlier two-delivery evidence retained |
| Do not continue does not execute | Real semantic pause case and authorization regression |
| Open application does not resume Graph | Shared application control regression |
| Duplicate message does not create execution | Inbox claim, store reopen and duplicate resume tests |
| Stale decision cannot replay | Completion-during-classification and approval-race tests |
| Failed upgrade keeps available predecessor | Delivery resolution regressions and opt-in real Docker upgrade test |
| Malformed model output preserves state | Model error and schema validation regressions |

## Explicit capability boundaries

The current scheduler resumes safe waiting/unknown checkpoints, retaining their budgets. Terminal failed nodes cannot be replayed in place: the runtime classifies them as bounded linked new attempts, preserving prior failure records and verified parents. It does not pretend to have resumed failed nodes. New recovery attempts are capped per request.

If an operation was claimed before a crash and there is insufficient evidence that dispatch occurred, it is not replayed automatically. Recorded successor attempts and observed terminal state are reconciled when available. An ambiguous interrupted dispatch requires diagnosis rather than risking duplicate side effects. This is a deliberate conservative result, not an assertion of exactly-once execution for arbitrary tools.

Latest successful source/browser upgrade before the controlled approval trial: 721c590879134f73bdee74dbeab8c761 at http://127.0.0.1:46147/index.html. Edge visually confirmed both footer lines. The later controlled approval task exposes http://127.0.0.1:45821/index.html and passed runtime browser acceptance; a separate native Edge screenshot attempt for that last version failed with no screenshot targets. Do not claim that screenshot exists.

All sixteen scenarios have listed coverage; they were not all run as fresh live DeepSeek browser conversations. No claim of general zero-error rates or exhaustive race safety is made. The aggregate routing metrics and raw decisions are in evidence/resume-audit-20261209.json. Wrong-target, requirement-loss and unsupported-claim rates require labeled scoring and are not reported as fabricated zeros.
