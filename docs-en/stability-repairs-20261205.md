# Stability repairs and offline validation — 2026-12-05

Priorities 1–5 are implemented. Priority 6 remains pending restoration of DeepSeek quota. No live model API calls were made in this repair batch. Historical failures and HTTP 402 records remain unchanged.

## Changes

- The official Docker test path uses the same trusted pytest/unittest runner before and after approval. Empty collection, swallowed failures and fixture functions wrapped in FunctionTestCase cannot count as passes. The runner digest is bound to the snapshot.
- Application storage keys, including *_DB_PATH and *_DATA_DIR, support restricted container-temporary paths and in-memory databases. This does not authorize arbitrary environment keys or host paths.
- Flask clients must be created in their worker thread. Static review and runtime ownership checks detect sharing, including caught thread errors.
- Flask startup honors create_app without double initialization; otherwise it executes main-entry initialization and normalizes the internal listening port.
- Data-bearing interactive deliveries require executable browser evidence: numeric fixed/API expectations, an interaction and chart/table changes. Missing evidence blocks final success. Malformed model responses retain bounded, redacted raw text, hashes and invalid argument-field details.

These checks are a minimum evidence threshold, not a complete external answer key. Custom test frameworks may require adapters.

## Validation

Full regression: 684 tests, 671 passed, 13 environment/optional-dependency skips, no failures or errors, 421.03 seconds. Targeted Docker and Chromium controls: 19/19 passed. The unchanged historical factory application passed 11 browser steps with the repaired default bootstrap. An unchanged application with API count 1 and UI count 0 was correctly rejected. A reproduced Windows extended-path SQLite URI compatibility issue was also repaired.

Evidence: `docs/evidence/stability-repairs-20261205/regression-final.json`, `targeted-final.json`, `original-factory-startup.json`, and `original-wrong-kpi-rejected.json`.

## Pending live validation

After quota is confirmed restored, freeze and run a fresh batch using a NEW output directory:

```powershell
python scripts/software_stability.py --output-dir docs/evidence/software-stability-repaired-newbatch --freeze
python scripts/software_stability.py --output-dir docs/evidence/software-stability-repaired-newbatch
```

Do not overwrite previous batches. Offline validation is not evidence that three fresh live-model rounds have passed.
