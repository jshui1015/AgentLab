# Dashboard oracle repair — 2026-12-06

The retained run 07ebcfa074db469598268a25641335ab failed on incorrect model-generated browser expectations. Unchanged final delivery sources passed both independently corrected offline Chromium plans: 34/34 and 35/35 steps, with no page errors. The historical FAILED status is unchanged. No third round or new live API run was started.

The 450-versus-510 discrepancy was in an intermediate invalidated QA round, not the final round. Active durations were 120+120+60+150=450 minutes; 510 incorrectly included a cancelled 60-minute booking. That plan also guessed Monday instead of Sunday, and 09:00 instead of 10:00 for the earliest busiest occupied hour. API-only checks wrongly compared a whole-month response with body text after the page was filtered to one day. The corrected plan preserves the fixed API oracle and the existing interactive UI checks.

The final round used different fixtures: 300 active minutes was already correct. Its failure was the busiest-hour expectation, corrected independently from 09:00 to 10:00. Fixture sets must not be mixed.

Generic runtime changes add bounded closed arithmetic witnesses for numeric assertions and an assert_api_value action separate from UI/API matching. The focused planner is instructed to independently derive aggregates and calendar/hour semantics using fixtures and approved conventions. Arithmetic inconsistency is rejected before browser execution and uses the existing bounded correction/evidence path. API-only assertions cannot satisfy required before/after UI and chart checks. Arithmetic consistency alone does not prove that fixture selection or business interpretation is correct.

Related regression: 46 passed, 9 skipped (55 run). Separate offline Chromium and related regression: 24 passed, including incorrect-value negative controls. Evidence: docs/evidence/dashboard-oracle-repair-20261206, containing original/corrected plans, independent calculations, corrections, identical final-source hashes and browser results. This is an audited replay, not three new live end-to-end passes.
