# Runtime reliability changes and validation

Implemented on `runtime-reliability`, based on frozen commit `5ecd262`. Existing failed runs and revision budgets are preserved.

- A persistent per-defect ledger tracks reproduction, expected/actual behavior, owners, attempts, failure history and runtime retest evidence. States: OPEN, AWAITING_RETEST, UNVERIFIED, RESOLVED. A different passing test cannot replace a named failed test entry.
- Final QA and publication check the exact delivery file set for Python syntax, identifiable local imports, templates and static assets. Dynamic dependencies still require execution tests.
- Declarative localhost HTTP acceptance uses fixed assertions outside agent-generated tests. The explicit `behavior_check: workshop_standard_http` profile runs 13 registration/cancellation/FIFO/restart checks in offline Docker and can override a model pass. Its route/data bindings are specific to the reference workshop app; other applications require matching profiles.
- Optional Graph `deployment` metadata declares framework, entry, container port, local health path and persistent directory. Validation rejects arbitrary commands, undeclared entries, external health URLs and paths outside /data. Runtime exposes AGENTLAB_DATA_DIR. Existing runs retain legacy detection.
- Common app commands retain a fast path. Other lifecycle expressions use strict model JSON, with runtime-owned current-conversation targets and explicit ambiguity handling.
- `python scripts/check_reliability.py --suite core|all` produces JSON reports and an infrastructure preflight. Missing Docker blocks full validation instead of counting tests as passed. Fixture bytes use canonical UTF-8/LF.

Full regression: 612 run, 600 passed, 12 platform-capability skips, zero failures/errors. Subsequent core boundary regression: 58 passed. Fixed external Docker acceptance: 13/13. A real browser verified registration and cancellation visibly update capacity. Real DeepSeek verified three paraphrased controls and two natural-language web deliveries, including an explicit deployment manifest and HTTP 200 JSON health response. Restricted QA approvals were reviewed by the coding assistant; these runs are not evidence of zero human intervention.

Evidence is under `docs/evidence/reliability-*.json`. See `docs/runtime-reliability.md` for detailed boundaries. Browser verification is an executed fixture case, not a universal automatic browser adapter; dynamic dependency discovery and platform-specific skipped safety checks remain limitations.

Later extension: [scoped authorization, reusable CLI/browser checks and upgrade rollback](runtime-optimization.md). The earlier test counts above describe the original checkpoint, not the latest regression.
