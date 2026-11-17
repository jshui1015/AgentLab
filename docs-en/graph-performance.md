# Short Graph workflows and independent-node parallelism

> English counterpart of [the source document](graph-performance.md). Documentation review: 2026-11-18. This translation follows the current source document; implementation, regression results, real acceptance and merge status are separate claims.
> Navigation: [Index](../docs/README.md) · [Architecture](architecture.md) · [Custom teams](custom-teams.md) · [Providers](llm-providers.md).

Structured collaboration requirements outrank algorithm keywords. Explicit Researcher/dependencies/separate deliveries or uncertain scope cannot be overridden by a short path. Custom teams do not use the default deterministic short plan.

Reduce simple-task model round trips before parallelizing real independent work. Keep ToolExecutor, workspace policies, approval/recovery and independent verification.

## Simple algorithms

planning.py first checks structured single-Coder eligibility and Python/artifact/permission limits; legacy JSON without planning retains compatibility. Eligible plans have one Coder for implementation/tests/documentation and one independent final Verifier. Grant necessary file/execution/clarification tools, not unrequested Git/web/cleanup. Complex requirements return to model planning. No planning/accept_task model calls; negotiation.skipped explicitly records runtime assignment. request_clarification and security remain.

Use short plans only for limited Python deliveries without networking/GitHub/deployment/database/UI complexity. Persist plan/planning_mode/parallelism/final-only review, reuse on resume, never replan/reaccept. Eligible single-Coder flows skip duplicate local review; strict/all approval is not weakened.

## Consolidated tests

Verifier combines boundary, randomized-reference and delivered-suite tests in one independent script. Import test modules, load with unittest.TestLoader().loadTestsFromModule(), combine TestSuite, run TextTestRunner and assert wasSuccessful(). Ordinary unit tests need no extra subprocess/container.

Without explicit CLI requirements, test-authoring rejects subprocess and explains direct loading. Requested CLI/stdin/stdout/exit behavior retains relevant checks and approvals. Standard TestSuite is in controlled risk-mode members; network/process/file-write/reflection rules remain, and all approves every execution. Failed tests may be repaired/retested; “one execution” must not hide failure.

Docker collects only changed declared outputs, not unused empty mount placeholders. Running tests before first writing README therefore does not falsely create overwrite approval. Bindings still include output existence/digest.

## Bounded context

- Coder gets local goal/criteria/artifacts/human messages/upstream summaries. Requirement tracking also retains original requirements, clarifications and scope; do not assume original_goal is absent. Avoid recursive histories/source bodies.
- Verifier checks the original goal. Prefetch complete declared files only up to 12000 characters/file and 24000 total; oversized files use read_file rather than pretending truncated text is complete.
- Keep structured decisions/answers and rejection/sorting facts. Filter messages to the node; full records remain queryable.
- Replace older write bodies with digests and bound older tool observations only in the model view. Preserve recent context and original checkpoint/tool logs.
- JsonAgent requests structured JSON initially. Each write_file writes one file; submit compact implementation then tests/docs separately. Bounded format/empty/truncation recovery remains, not full-task replay.

## Parallel complex tasks

```bash
python -m src.cli.app run --task tasks/example.json --workers 2
# 排查或对照时使用串行
python -m src.cli.app run --task tasks/example.json --workers 1
```

Application default 2 workers, range 1–4; AGENTLAB_GRAPH_WORKERS also configures it. Resume reuses the saved value. GraphScheduler itself defaults serial; only application handlers with verified file contracts opt into parallelism.

Batch only ready, independent, nonconflicting outputs without parent/child delegation relationships. Coder/review directories isolate task/node/attempt; model histories are not shared; parallel Researcher/local Verifier get separate clients. Final Verifier waits for required artifacts. execution.parallel_batch records actual batches.

The main thread exclusively negotiates, mutates state/event seq/checkpoints and saves worker returns. Workers only run handlers; copied ContextVars carry progress observers. Rework waits until the batch finishes to avoid invalidating in-flight branches.

A human-waiting node pauses safely only after other in-flight batch members finish/save. Successful branches do not rerun; multiple requests retain attempts. Interruption leaves unsafe parallel:... state, never inferred results/replay. UNKNOWN remains; nested delegation stays serial.

## Validation and historical observations

```bash
python -m unittest tests.test_graph_performance -v
python -m unittest discover -s tests -v
python -m src.cli.app run --task tasks/fibonacci.json
# 记录真实模型与容器调用数
python scripts/real_graph_performance.py --task tasks/fibonacci.json
```

Barriers prove handlers overlap rather than return sequentially. Tests check final dependency waits, isolation, main-thread saves, multiple human waits, same-attempt recovery, interruption safety, conflicts/dependencies and failure propagation. Call counts verify no planner/accept model on short paths. Context tests protect history, clarification facts and file grants.

[Real evidence](../docs/evidence/real-short-algorithm-performance.json) contains real HKGAI/Docker counts/durations, commit SHA, dirty flag and source digests. A development run is not a frozen-set statistical improvement; dirty is not a frozen commit.

Run 07634d089b2746118edfba855a548403 SUCCEEDED: 2 nodes, attempt 1 each, 0 revisions, 8 model calls (Coder 5/Verifier 3), 2 Docker calls, about 17.06 active seconds, no human wait. Terminal resume preserved counters/timing. Verifier used prefetched files without per-file model reads.

Earlier development success (12 calls, 24.41 seconds) and failures/pauses remain in development_runs, not merged into a formal controlled comparison. Parallel correctness uses barriers/workspace/recovery tests, not a real complex-task throughput claim. Historical final tests: 13 performance, 316 full-suite passed. real_graph_performance.py records calls/time/source version and stops at approvals without auto-approving.
