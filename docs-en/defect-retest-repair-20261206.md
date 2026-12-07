# Defect retest closure repair — 2026-12-06

The scheduler now forwards unresolved defects to their final reviewer. Runtime-owned retests resolve only uniquely declared delivered test files, never shell commands from defect text. Each selected suite runs twice with distinct execution IDs; the same repeat remains idempotent on resume. Independent QA is still mandatory. Failures and missing evidence remain blocking.

Existing permissions and read-only sandbox restrictions remain in force. Repeated runs reuse only eligible snapshot-scoped grants; a single-use approval cannot authorize a different execution sequence. The ledger stores defect IDs, actual execution IDs, script paths and source hashes.

Real DeepSeek Flash validation of unchanged retained delivery: two fresh pytest executions each passed 9 tests, followed by 13 independent QA tests; both prior defects resolved in a separate validation record, approximately 24.33 seconds. The historical FAILED run is unchanged. No new full Task1→Task2 sequence was claimed.

Full regression at this repair version: 684 passed, 44 skipped (728 run). Extended regression: 68 passed, 1 skipped (69 run). Later natural-language control changes are validated separately. Evidence: docs/evidence/defect-retest-repair-20261206/.
