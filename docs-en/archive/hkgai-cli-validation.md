# Real HKGAI validation of the unified CLI

> English counterpart of [the source document](../../docs/archive/hkgai-cli-validation.md). Documentation review: 2026-11-18. Archived phase record (2026-11-18): original scope, figures and conclusions retained. Historical record / phase baseline: original scope, test counts and conclusions are retained. They are not claims about the current feature limits or latest acceptance results.
> Navigation: [Index](../README.md) · [Architecture](../architecture.md) · [Custom teams](../custom-teams.md) · [Providers](../llm-providers.md).

Local .env, teacher gateway and t2_hkgai-v3_fp8_1m_e7 were used through src.cli.app run. Generated Python actually ran in Docker; model responses were not mocked.

## Results

| Task | Run ID | State | Process time | Notes |
| --- | --- | --- | --- | --- |
| Min-heap | df0dac649ddb43a8abf825440aebe7c2 | FAILED | 91.009 s | Implementation passed local review; test output truncated; docs connection/timeout failure |
| Min-heap | 284878c8df1c4f1bafb6be1c3a3a90e5 | FAILED | 6.777 s | Missing final-Verifier dependency rejected before execution |
| Min-heap | 31cda5eea20946a1b584ad1814e2fea5 | FAILED | 104.413 s | Researcher mistook analysis for delivery review; failure cancelled final node |
| Word count | 59aeb7fe1a214f38a05c3cab9565a243 | SUCCEEDED | 132.669 s | 3 nodes succeeded, 3 executions, 0 revisions |

These used different development versions: increased budgets/timeouts, clarified final dependencies, then repaired Researcher prompt. They are not a frozen-configuration formal success-rate sample. Failed records remain in their run directories.

## Successful chain

Plan: coder_script, coder_run, verifier.
1. First Coder read input, wrote word_freq.py, executed Python and passed local independent verification.
2. Second Coder received declared artifacts, executed the script, produced result.md and passed local review.
3. Final Verifier checked declared inputs/report; runtime published deliverables.
4. status/metrics read the same run: 3/3, 100%, zero revisions; historical cross-resume timing N/A.

Report content (retained verbatim):

```markdown
# 词频统计

- agent: 2
- team: 1
```

Published runs/59aeb7fe1a214f38a05c3cab9565a243/result.md; code/execution/verification in graph.json and SQLite alongside it. runs/ is ignored by Git.

## Changes and reproduction

Raised HKGAI default budget 2048→8192 and timeout 60→90 seconds, without executing truncated responses or retrying network failures automatically. Required final Verifier dependencies on all other nodes. Researcher must complete analysis rather than evaluate unexecuted Coder work. .env.example used teacher configuration without keys.

150 full regressions passed after budget/truncation tests; another 11 application-run tests passed after prompt revision.

```bash
python -m src.cli.app run --task tasks/word_count.json --max-revisions 1
python -m src.cli.app status --run-id 59aeb7fe1a214f38a05c3cab9565a243
python -m src.cli.app metrics --run-id 59aeb7fe1a214f38a05c3cab9565a243
```

A new run consumes real quota and creates a new ID; the plan may differ. Tokens/cost were not collected. This round did not validate approvals, GitHub push, memory, action replay or formal course scores; the heap did not pass end-to-end in this round.
