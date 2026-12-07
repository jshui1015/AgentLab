# Continuation scope repair — 2026-12-06

The live batch was stopped after round 2 at the user's request. Round 3 was not started. Both Task 1 runs succeeded; both Task 2 runs failed. No new live model calls were made after stopping.

Test consumers now receive runtime Python, templates, CSS and JavaScript from their existing upstream dependency graph, including separately owned frontend nodes. Unrelated branches remain isolated. Required producer dependencies are persisted by the existing plan-completion path.

Browser plans must explicitly synchronize the page after synthetic API writes. Genuine automatic-refresh checks must declare live_update and are never silently reloaded. Missing/ambiguous numeric selectors and mismatched visible/API filter contexts are recorded as UNVERIFIED contract failures, without triggering business-code rework. Actual numeric discrepancies remain application failures. Invalid selectors are not automatically rewritten.

Targeted regression: 24 passed, 4 skipped. Offline Docker Chromium regression: 15 passed, including negative controls for missing selectors, mismatched filters and incorrect UI values.

Important: round 2 ultimately recorded UI KPI 450 versus expected 510. These changes do not prove that discrepancy resolved, nor establish three successful live sequences. Historical failed runs remain unchanged.

Full regression: 700 tests, 658 passed, 42 skipped, no failures; 235.549 seconds. Docker Chromium checks were executed separately as noted above.

Follow-up correction: the 450/510 feedback was an intermediate invalidated result; the final failure concerned the busiest-hour expectation. Both are now independently audited and replayed successfully. See [Dashboard oracle repair](dashboard-oracle-repair-20261206.md).
