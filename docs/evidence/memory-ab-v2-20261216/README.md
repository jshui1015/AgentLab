# Repeated Paired Memory A/B Evidence (`memory-ab-v2-20261216`)

- **Revision**: `06afc4725a8224c96a0d45b0743685c565c59748`
- **Model**: `deepseek-flash` (observed rolling model alias returned by DeepSeek API; no fixed snapshot ID exposed)
- **Execution environment**: Docker `29.9.2` isolated `run_python` containers; `internet_search_enabled=false`; `max_workers=1`; `max_revisions=1`; `request_limit_per_run=16`; `output_tokens_per_call=4096`; randomized within-pair order (`seed=20261216`).
- **Organic source tasks A** (zero hand-crafted memory seeding):
  - `doc_report`: `845a3eb7aa5146408cca274c72066842` (`SUCCEEDED`, 0 revisions, 4 memories written, SHA-256 `7a4e8a1a1b75...`)
  - `file_cli`: `351a9ab83326405ba625cf640f439b1e` (`SUCCEEDED`, 0 revisions, 3 memories written, SHA-256 `11e302d0a8a5...`)
  - `software_dev`: `730aed53c1b146aeb607720d4254c05e` (`SUCCEEDED`, 0 revisions, 3 memories written, SHA-256 `9b0cf35d0c18...`)
  - Note: Pre-fix source attempts (`source_tasks_pre_run_python_fix.json`) before granting `run_python` to `verifier` are archived separately.
- **Planned vs completed (full 30 / 30 pairs = 60 valid runs)**:
  - Planned: **30 pairs (60 runs = 3 families × 2 variants × 5 repeats)**.
  - Repeats 1–4 (`P01`–`P24`, 24 pairs / 48 runs) completed cleanly on `2026-12-16`.
  - Repeat 5 (`P25`–`P30`, 6 pairs / 12 runs) originally failed symmetrically on both arms on `2026-12-16` due to `DeepSeek HTTP 402: Insufficient Balance` and was rerun on `2026-12-18` after replenishing API balance using the identical frozen SQLite snapshots (SHA-256 verified), randomized order (`seed=20261216`), and budgets. All 12 original HTTP-402 interruption records are preserved intact in `records_with_http402_archive.jsonl`.
- **Key findings (complete 30 pairs / 60 runs)**:
  - **All 30 pairs**: Memory OFF `21/30 (70.0%)` vs Memory ON `24/30 (80.0%)` (`+10.0 pp`, 95% pair-bootstrap CI `[-3.33, +23.33] pp`; 20 both-pass, 4 ON-only, 1 OFF-only, 5 both-fail; exact McNemar `p = 0.375`, not statistically significant at `alpha = 0.05`).
  - **Explicit-spec (`n = 25`)**: OFF `21/25 (84.0%)` vs ON `24/25 (96.0%)` (`+12.0 pp`, 95% CI `[-4.0, +28.0] pp`; `p = 0.375`).
    - `file_cli` (`n = 10`): OFF `7/10 (70.0%)` vs ON `10/10 (100.0%)` (`+30.0 pp`, 3 ON-only vs 0 OFF-only, `p = 0.25`).
    - `software_dev` (`n = 10`): OFF `9/10 (90.0%)` vs ON `9/10 (90.0%)` (1 ON-only vs 1 OFF-only, `p = 1.0`).
    - `doc_report` explicit (`n = 5`): OFF `5/5 (100.0%)` vs ON `5/5 (100.0%)`.
  - **Convention-reuse (`n = 5`, `doc_v1_kpi_convention`)**: `0/5` on both arms (`0.25` check-item score on both). Organic Source Task A succeeded without rework and therefore did not record verbatim audit-footer/tag strings in its experience summary.
  - **Active latency**: median paired diff `ON - OFF` was `-1.26 s` (IQR `12.71 s`; mean `-1.41 s`, 95% CI `[-6.90, +3.86] s`) across all 30 pairs, and `-1.26 s` (IQR `11.58 s`; mean `-2.42 s`, 95% CI `[-9.39, +4.18] s`) across the 20 both-passed pairs (no statistically reliable speedup).
  - **Rework & API usage**: total revisions `6` (OFF) vs `7` (ON); HTTP calls `436` (OFF) vs `428` (ON); total tokens `3.67M` (OFF) vs `3.61M` (ON).

## Files
- `protocol.json` — Frozen experiment design
- `run_manifest.json` — Run environment & commit metadata
- `source_tasks.json` & `source_tasks_pre_run_python_fix.json` — Organic Source Task A records
- `records.jsonl` — Complete 60 valid run-level records (`P01`–`P30`)
- `records_with_http402_archive.jsonl` — Original 12/16 log preserving the 12 Repeat-5 HTTP-402 interruption records
- `paired_results.csv` — All 30 paired comparisons
- `summary.json` — Full stratified statistics
- `Figure_10.{png,svg}` & `Figure_11.{png,svg}` — Publication charts (Times New Roman, bold large-font, borderless palette)
