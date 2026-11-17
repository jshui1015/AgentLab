# Runtime approval: existing-file changes and Git commits

> English counterpart of [the source document](../docs/runtime-approval-policy.md). Documentation review: 2026-11-17. This translation follows the current source document; implementation, regression results, real acceptance and merge status are separate claims.
> Navigation: [Index](README.md) · [Architecture](architecture.md) · [Custom teams](custom-teams.md) · [Providers](llm-providers.md).

Initial scope: Coder overwrite/update/delete and git_commit, reusing existing waiting/decision/resume commands. Python covers Coder and both Verifiers: [snapshot approval](python-execution-approval.md). One-time fetch_url is [supported separately](one-action-permissions.md); other extra privileges are not open.

## Entry checks

approval_policy.py inspects actual targets before ToolExecutor dispatch: allow, request approval, or reject unauthorized/unsupported/invalid targets. The action parser accepts original arguments only; models cannot supply runtime_binding, approval IDs, identities or attempts.

| Action | Decision | Bound target |
| --- | --- | --- |
| New write_file | Execute | No human request |
| Overwrite write_file | Wait | Workspace, resolved path, original arguments, old/new SHA-256 |
| update_file | Wait | Same overwrite binding |
| delete_file | Wait | Workspace, actual path, old SHA-256 |
| git_commit | Wait before commit | Workspace, Git directory, HEAD, index digest, proposed file content/modes, message |
| git_push | Existing separate approval | Actual remote/ref/commit SHA |

Escaped paths, read-only input changes, ungranted tools and unsupported types fail before requesting; approval cannot elevate them. Commits must use the isolated workspace, never parent fallback or symlinked paths. Missing update/delete targets and empty commits fail, not become valid through approval.

Commit proposal inspection is read-only: no premature git add/index/history mutation. Empty paths binds the actual index; specified paths bind those regular files. Resume resolves/rechecks targets and dispatch rechecks again. MISMATCH causes a fresh request; old approvals cannot execute. Deleted overwrite targets also produce a new binding for review.

No cross-editor file lock or Git transaction lock prevents uncooperative concurrent mutation: a check-to-write/commit race remains. Do not claim arbitrary malicious concurrency is solved. Regressions cover changes during waiting, modes and index updates.

## One-time execution and recovery

Execution remains idempotent by request_id. Successful overwrite/delete/commit changes its own digest; repeated approval returns the original execution record rather than repeating. RUNNING yields UNKNOWN and stops, never guessed/replayed. New actions/attempts are reevaluated.

Decisions write only approval.sqlite. Graph retains its existing attempts/events/timing. Local/final Verifiers receive backend-verified human_approvals (request ID/action/status/resolved_at), separate from requirement clarifications. No requirement question does not mean no approval. Sensitive parameters do not enter run events.

## Validation

`python -m unittest tests.test_runtime_approval_policy -v` covers reject/approve/stale for file actions; unchanged index/history on commit rejection; one approved commit; target/index/mode changes; symlinks/ungranted tools. Cross-process Git tests approve commit and push separately.

`python scripts/real_runtime_approval_acceptance.py` reruns all six scenarios by default. --category commit selects commits; --continue explicitly skips previously successful cases. Real HKGAI/Graph/CLI/SQLite/local Git, no GitHub writes. Model timeout fails and retains state, without approval bypass or simulated fallback.

[Evidence](../docs/evidence/real-runtime-approval-policy.json) checks unchanged rejected targets/history, original execution_id on approval reuse, and stale → WAITING_APPROVAL → new approval. An earlier real run 34340bc46a6b48e1abaaeda45dd1c7c5 exposed missing approval facts for Verifier and was retested after repair; connection failures are not passes.

## Historical results

- 279 deterministic full-suite regressions passed.
- Six real HKGAI scenarios SUCCEEDED. Overwrite reject/approve/stale: ee1fd1d2dc534f349aa4c36b80400c0d, 7ccfa56961764b4bb2be4aa26d0d2783, d7d00f69ee3b4de0832f86c5bcb68136. Commit retests: 337129fb5a4f4830bd3e4c73659dc21d, 1effb093940c4eaaa72ecb8f61339e0f, 512f27e4dde54e4994eb757645e991f2.
- Database audit: rejection 0 executions; approval 1; stale old approval 0/new approval 1, with actual bindings/digests.
- Real commit→push retests separately approved commit then approved/rejected push: fd8bbe09b51749cf84350b43968c5193 and 75f90c722f2f44d29b51f4ba14d5f1cb, both SUCCEEDED. Each had 2 requested/resolved events and stable terminal metrics on resume. [Two-stage Git evidence](../docs/evidence/real-git-approval-metrics-policy-v2.json) supplements, not overwrites, the historical push-only handoff.
