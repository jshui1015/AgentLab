# Real browser Task 1 → Task 2 verification — 7 December 2026

The final pair used the real configured DeepSeek API and the teacher's saved software-team roles. Both original task prompts were submitted through Gradio at port 7863 in one new conversation. A necessary Task 1 clarification selected shared SQLite, no login, names on bookings, and arbitrary same-day times with overlap rejection. No extra development hints, generated-business-code edits, checkpoint edits or forced success states were used in this final pair.

| Stage | Run | Workflow | Total elapsed | Independent Python tests | Browser steps | Development reworks |
|---|---|---|---:|---:|---:|---:|
| Task 1 | `8069459c634349e18b00faa281a902e5` | SUCCEEDED | 61.60 s | 18 passed | 1 smoke step plus feature verification | 0 |
| Task 2 | `9e6206bd513941bba1dec33548ec0223` | SUCCEEDED | 85.67 s | 6 passed | 46 passed plus feature verification | 0 |

Task 2 needed one automatic browser-contract selector repair. It preserved fixture data, expected numbers and all original assertions. This was a QA-contract repair, not a development rework. Each task's implementation, documentation and final QA nodes succeeded on their first attempt. Human wait in the recorded Graph timing was zero; clarification and our post-delivery browser operations are outside those timings.

## Product verification

Actual browser interaction additionally confirmed booking, overlap rejection, cancellation, rebooking, inherited live data after upgrade, date-filter updates of tables and charts, cancellation retention and exclusion from active usage, and data persistence after natural-language restart. After cancelling and rebooking a 60-minute booking the dashboard showed **1 active booking, 1 cancellation, 60 reserved minutes and 50% cancellation rate**, including after restart. See `browser-observations.json` for the sequence.

Current local dashboard: <http://127.0.0.1:44974/dashboard>. This URL depends on the local application remaining running.

## Runtime corrections

- Separate the concise QA verdict from browser-plan generation, with independent bounded format recovery and raw-response evidence.
- Remove contradictory finish-envelope instructions from browser-plan generation; narrowly normalize the browser_checks wrapper and optional JSON transport hint, then retain strict schema and permission validation.
- Preserve fixtures and numeric oracles during bounded selector/navigation repair; use actual source routes and visible browser links as navigation evidence.
- Always restore the behavior-test start page after feature-entry probes, including failed probes. Keep feature failures visible instead of contaminating subsequent selectors.
- Allow the second bounded selector repair when a remaining locator failure coexists with a feature failure.
- Clarify landing-page feature text versus downstream detail controls; require real public state transitions when verifying transition metrics.

## Regression result

The final combined run passed **39 tests**:

`python -m unittest tests.test_browser_planning_protocol tests.test_browser_test_repair tests.test_browser_form_assignment tests.test_feature_entries tests.test_application_runs`

Environment: `PYTHONUTF8=1`, `GIT_CONFIG_COUNT=0`, `AGENTLAB_EXTENDED_DOCKER_TESTS=1`. Includes real offline Docker browser checks. An earlier run without the Git environment correction failed because the host injected an incomplete `GIT_CONFIG_COUNT` configuration; it was rerun with the corrected environment and passed.

## Earlier failed attempts remain recorded

The preceding browser pair (`879034d4…` → `5b64f93b…`) reached Graph success but our browser inspection found cancellation statistics did not follow the real Cancel button. Follow-up runs `b5ba25ea…`, `02185aad…` and `0e813480…` did not reach valid final acceptance. They exposed navigation, protocol-envelope and selector problems; their original run records were retained. They are not counted as successful runs. The final fresh pair above was run after the runtime corrections, with the original prompts.

The evidence demonstrates one completed fresh end-to-end pair, not a statistical guarantee that every future generated application will succeed. Non-fatal ResourceWarning and datetime deprecation warnings remain in generated-app test logs; they did not cause failures.
