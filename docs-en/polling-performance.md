# Polling and trace performance (2026-12-04)

## Measurements before choosing changes

Two real successful web runs were inspected using recorded generation/tool intervals plus checkpoint-owned metrics:

| Run | Observed model wall | Observed tool wall | Other active estimate | Human wait | Total |
|---|---:|---:|---:|---:|---:|
| f3c93175… | 19.80 s | 2.34 s | 0.95 s | 104.74 s | 127.95 s |
| 21864d2c… | 42.56 s | 3.89 s | 1.89 s | 189.02 s | 237.46 s |

Most elapsed time in these samples was human waiting. Models dominated active execution. This change targets redundant monitoring overhead; it does not claim to reduce model latency or approval requirements.

## Implemented

- Deployment monitor results are cached for 15 seconds in a bounded 256-entry cache. Cache keys include the state path and file signature. File updates invalidate old records. Explicit user commands and start/stop operations force a live check. Returned values cannot mutate cached state.
- History rendering is passive and never invokes Docker. Missing state reads do not create deployment folders. Container checks have a three-second timeout and concurrent cache misses are coalesced under a lock.
- Deployment polling: 2 seconds while startup is pending, 5 seconds for unfinished tasks, 30 seconds for live/unavailable services, disabled for stable stopped/failed/non-app terminal deliveries. Conversation changes and control replies reactivate/update monitoring as needed. Unexpected container exits may take up to approximately 30 seconds plus query timeout to become visible.
- The Trace panel only polls while open and the task is unfinished. Terminal tasks stop polling and retain manual refresh. Selecting a new task refreshes an open panel.
- Execution details expose timing_breakdown and observed model/tool/other-active metrics. Parallel calls are unioned, nested model/tool overlap is reported separately, and incomplete spans remain unknown. Sum-of-call durations are retained separately from wall durations. These are observed spans, not a CPU profiler or an exhaustive allocation of total time.

## Verification

Real Docker sample: 5 forced reads made 5 Docker calls (0.565 s); 100 cached reads made zero Docker calls (0.040 s); 100 history renders made zero Docker calls (0.054 s). Counts were recorded around the actual Docker adapter. Different iteration counts are reported explicitly; these timings are not a task-level speedup estimate.

Six focused regression checks cover passive rendering, TTL expiry, force refresh, file invalidation, mutation isolation, terminal cadence and overlapping interval accounting. Existing deployment/chat/trace checks and a Gradio build passed. Full regression results are in `docs/evidence/performance-regression-full.json`; measurements are in `docs/evidence/performance-polling-real.json`.

Final full regression: 618 run, 606 passed, 12 platform-capability skips, zero failures/errors. All 64 core checks passed. Skipped checks are not counted as passed.
