# Runtime optimization batch — 2026-12-04

This batch extends the reliability work without replacing the scheduler, checkpoint or tool permission mechanisms.

## Approval reuse

A new approval for a read-only Python **test entry** explicitly states that the exact snapshot may be executed again by the same Agent in the same task. Successful execution is required before reuse. Workspace, subtask and attempt may differ; entry, all snapshot bytes, effective tool permissions, policy/phase, CLI guard and immutable sandbox/image configuration must match. Writable artifact executions and additional permission grants are excluded. Historical one-time approvals are not upgraded. `AGENTLAB_PYTHON_APPROVAL=always` retains mandatory review. Reuse re-executes the test; it does not substitute a prior successful result. The source request is recorded in SQLite `authorization_reuse`, tool events and Trace metadata. Changed code/image/permissions trigger a fresh decision.

## Fixed external checks

Three opt-in `behavior_check` profiles run trusted fixtures in offline Docker after final model approval. A failed check overrides approval and enters normal rework; infrastructure failure remains unverified. Entry must be delivered `app.py`, with `--input PATH --output PATH`:

| Profile | Fixed interface and oracle |
|---|---|
| `text_cleanup_cli` | UTF-8 text: collapse whitespace per nonblank line, omit blank lines, final newline; empty input produces empty output. |
| `csv_totals_cli` | CSV `category,amount` to JSON category totals; repeated categories, decimals, negatives, Unicode and empty input. |
| `stats_json_cli` | JSON number array to JSON count/sum/min/max/mean; empty array uses count=0, sum=0 and null min/max/mean. |

Correct implementations and plausible faulty implementations (copy without cleanup, overwrite repeated category, wrong sum/mean) are tested. These are explicit contracts, not automatic scoring for every arbitrary CLI. Existing workshop and dashboard checks remain available.

## Reproducible browser checks

Build the preinstalled image once:

```powershell
docker build -f docker/Dockerfile.browser-acceptance -t agentlab-browser-acceptance:1.64.1 .
```

Playwright Chromium runs inside a read-only, capability-dropped Docker container with no external network and temporary writable data. Static HTML, Flask and standard Python HTTP-server adapters are supported; the image contains pinned Playwright 1.64.1 and Flask 3.1.2. Browser binaries come from the [official Playwright Docker image](https://playwright.dev/python/docs/docker).

Optional task JSON `browser_checks` contains `entry`, `framework`, local `path` and a closed `steps` array. Actions are fill/click/select/check/assert_visible/assert_text/assert_attribute/assert_count/capture/assert_changed. Capture can use `mode: screenshot` to compare actual rendered pixels. No arbitrary JavaScript/evaluate or shell commands are accepted. A test must assert expected values as well as change: a changing chart alone does not prove correctness. Page exceptions, console errors and HTTP errors fail acceptance. Missing image/startup failure never count as a pass. The plan is an explicit external acceptance contract; the system does not infer a reliable oracle for every generated page.

Example field:

```json
{"browser_checks":{"framework":"static","entry":"index.html","path":"/","steps":[{"action":"capture","selector":"#chart","name":"before","mode":"screenshot"},{"action":"fill","selector":"#start-date","value":"2026-12-02"},{"action":"click","selector":"#apply"},{"action":"assert_text","selector":"#booking-count","value":"1"},{"action":"assert_changed","selector":"#chart","name":"before","mode":"screenshot"}]}}
```

The final Graph review runs these checks on its exact artifact snapshot. Replay a saved contract against the published package:

```powershell
python scripts/check_browser.py --task tasks/my_task.json --artifacts runs/RUN_ID --report browser-result.json
```

Real Chromium tests cover form submission, date selection, expected statistics, SVG attributes and chart pixel changes. A chart that fails to update and a page with a JavaScript exception are deliberately rejected.

## Model round trips

Validated `single_coder` document tasks now use one Coder plus an independent Verifier, skipping planner/negotiation calls. Research, role/dependency requirements, uncertain tasks and deployment work retain their existing planning path. `read_files` reads up to eight inputs in one model action while checking every path through the existing executor. Truncated output is marked. Old batch-read observations use the existing context compaction mechanism. Flags `AGENTLAB_DOC_SHORT_PLAN=0` and `AGENTLAB_BATCH_READS=0` restore the comparison baseline.

Two order-crossed live DeepSeek Flash pairs used the same synthetic inputs, task, model, memory-off setting, one worker and one revision budget. Each output passed an independent four-line arithmetic oracle:

| Pair | Baseline | Optimized | Model calls |
|---|---:|---:|---:|
| 1 | 13.896 s | 7.223 s | 10 → 5 |
| 2 | 15.724 s | 6.599 s | 10 → 5 |

Mean wall time was 14.810 → 6.911 seconds (53.3% reduction) for this task. This is a small scenario-specific experiment, not evidence of universal or statistically stable speedup. Re-run with `python scripts/paired_document_performance.py`; it uses the configured real API and costs quota.

## Follow-up application upgrade

Runtime follow-up lineage identifies the preceding verified run; the model cannot name arbitrary containers. The old container label and its actual `/data` volume must match. During migration the old process is briefly paused, its data volume is copied into a separate candidate volume, old source files/caches are removed, and the new verified snapshot starts with the copy. Only after candidate health succeeds is the old process stopped. Candidate failure unpauses/restores the preceding application and preserves its original volume. Restarting an initialized candidate retains its own current data instead of re-copying stale predecessor data.

This is a local version switch with a maintenance pause, not zero-downtime deployment. It copies data rather than inventing database-schema migrations. Data-directory changes and runtime data/source collisions require explicit migration. Old volumes are retained; tests clean up only their own test resources. Health success does not substitute for business/browser acceptance.

## Evidence and regression

- `docs/evidence/extended-acceptance-real.json`: fixed CLI positive/negative cases and real Chromium results.
- `docs/evidence/app-upgrade-real.json`: live data preservation, restart and failed-candidate rollback (temporary test URLs are not persistent deliverables).
- `docs/evidence/paired-document-performance-real.json`: four live model runs, reports, call counts and timings.
- `docs/evidence/extended-reliability-regression.json`: unified final regression.

```powershell
$env:AGENTLAB_EXTENDED_DOCKER_TESTS='1'
python scripts/check_reliability.py --suite all --report docs/evidence/extended-reliability-regression.json
```

The opt-in flag enables the expensive fixed browser/CLI/upgrade/authorization integrations. Without it, those tests are reported skipped, never counted passed.

Validation completed: full suite 627 tests, 615 passed, 12 platform skips, zero failures/errors. After final cleanup/trace changes, 11 targeted tests (including real Docker/Chromium) passed with zero skips. Graph routing tests additionally prove external rejection prevents publication.
