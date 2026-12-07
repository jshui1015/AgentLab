# Live validation after DeepSeek quota restoration — 2026-12-05

Quota is usable again. The repaired system has NOT passed the full software sequence. Three fixed-version natural-language rounds produced Task 1 success 3/3 and Task 2 success 0/3; complete successful sequences: 0/3. Each round used a separate custom-role group and continued Task 2 in that same conversation. No generated business code was manually patched.

The final batch preserved the same source hashes between rounds. Earlier batches stopped at safe approval checkpoints and remain separate. Two browser-contract fixes were made before the final freeze: complete shared contract instructions and step-indexed feedback aggregating malformed fields. Related regression: 36 passed, 1 skipped (37 total).

Remaining blockers:

1. Round 1 Task 2: referenced dashboard.js was absent from the final delivery manifest. Integrity checks correctly rejected it, but two rework cycles did not repair the closure.
2. Round 2 Task 2: README consumed a test artifact without its direct producer dependency. Handoff failed; resume also rejected the graph. The invocation failed while the persisted checkpoint still reports WAITING_APPROVAL. Do not label all checkpoints terminal.
3. Round 3 Task 2: malformed DSML output, followed by read_files.arguments.paths as an array conflicting with the current string-only action protocol. Redacted raw responses and field diagnostics were retained.

Approved pytest runs collected real tests and reported genuine failures (including 3 failed/13 passed and 1 failed/15 passed). Concurrent Flask tests used worker-owned clients. Some Flask imports still required review. No final dashboard browser contract completed in this batch, so live numeric KPI/API acceptance remains unproven.

See docs/evidence/software-stability-contract-diagnostics-20261205/summary.json for timings, approvals, model calls, run IDs and exact test tails; protocol-failures.json retains redacted protocol evidence. The Chinese report contains the complete result table. Old failures and HTTP 402 records were not overwritten. The earlier 684-test full regression predates these additional prompt/diagnostic changes and is not represented as a fresh full-suite result.
