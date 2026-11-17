# Python execution-snapshot approval

> English counterpart of [the source document](../docs/python-execution-approval.md). Documentation review: 2026-11-17. This translation follows the current source document; implementation, regression results, real acceptance and merge status are separate claims.
> Navigation: [Index](README.md) · [Architecture](architecture.md) · [Custom teams](custom-teams.md) · [Providers](llm-providers.md).

Coder, local Verifier and final Verifier use ToolExecutor. Default risk mode requests approval based on review findings; explicit all (or another non-risk value) approves every execution. Both use controlled snapshots. Approval is not proof that arbitrary Python is safe: it approves one identity/attempt/file snapshot/restricted environment.

## Binding and execution

A private execution copy manifests every mounted code/dependency/data/document file with relative path, size and SHA-256. Bind normalized entry, task/node/Agent/attempt, verification phase, immutable image ID, arguments, timeout, no-network mode and resource limits. The model cannot supply bindings.

The documented snapshot accepts regular workspace .py/.txt/.md/.json/.csv, rejects symlinks/other types, and limits sources to 256 files/8 MiB. Git metadata and Python caches are excluded. Previews show entry/code/manifest/workspace/environment; truncated long-code previews require full-file/digest review.

Resume builds a new copy and compares bindings. Changed helpers, data, artifacts, tests or environment invalidate approval even with an unchanged entry; request again without starting Docker. Recheck the final copy after registering execution, then mount that same copy, not the mutable original directory.

Code/inputs are read-only. Coder may have per-file writable mounts only for declared document/data outputs, collected after success; Python-code outputs cannot be writable. Verifier's entire copy is read-only; tests use /tmp. Docker: read-only root, no network, 1 CPU, 256 MiB, 64 processes, all capabilities dropped, default 30-second timeout.

## Pause/resume

```bash
python -m src.cli.app requests --run-id <运行ID>
python -m src.cli.app approve --run-id <运行ID> --request-id <请求ID>
# 或 reject --reason "拒绝原因"
python -m src.cli.app resume --run-id <运行ID>
```

Coder reuses its loop continuation. Verifier saves workspace/history/steps/action/request ID; directories survive process exit. local_verifier retains completed Coder results and resumes verification, not generation. final_verifier has its own phase. Repeated pending resume waits on the same request without more steps/attempts.

Rejection is a real failed tool result; unexecuted tests cannot count as passed. Completed approvals reuse execution records; RUNNING/UNKNOWN cannot replay. Files changing after successful tests require retesting/reapproval. Events use actual Verifier identity/phase; local review remains in the original node attempt.

## Validation

- `python -m unittest tests.test_python_execution_approval -v`: real CLI/SQLite/Graph, controlled model/container launcher. All three entries cover approve/reject and entry/dependency/input/environment changes; Verifier additionally covers artifact changes, one execution for a new approval, repeated waiting, original attempt and stable terminal metrics.
- `PYTHONPATH=. python scripts/python_snapshot_docker_acceptance.py`: real Docker read-only code, writable declared outputs/collection and reuse.
- Real HKGAI heap evidence: docs/evidence/real-python-execution-approval.json.

Legacy single-Agent/team diagnostics still call historical runner APIs and are not safety-acceptance entry points for this policy.

## Historical real results

Run 532695813ebb426085cee4b486a2ba73 SUCCEEDED: 6 nodes, all attempt 1, zero revisions. Real HKGAI paused before Coder, local Verifier and final Verifier tests; each approval resumed in a new process. Seven Python executions each had one successful record; another 3 approvals deleted temporary test scripts.

Reusing every original Python approval returned its execution_id. Terminal CLI resume added no executions and preserved metrics/timing. Delivered heap.py/test_heap.py/README.md; unittest ran 22 tests. A test report was written to declared test_run_report.txt, demonstrating read-only code plus output collection.

280 full-suite regressions passed; a later boundary test with 5 denial categories also passed. One cross-process test covered 20 controlled scenarios. Real HKGAI/Docker evidence is separate from substitutes. Total elapsed includes service-quota-related approval pauses, explaining why it exceeds active time; actual waits were not subtracted.
