# Real HKGAI integration report

> English counterpart of [the source document](../../docs/archive/hkgai-integration-report.md). Documentation review: 2026-11-18. Archived phase record (2026-11-18): original scope, figures and conclusions retained. Historical record / phase baseline: original scope, test counts and conclusions are retained. They are not claims about the current feature limits or latest acceptance results.
> Navigation: [Index](../README.md) · [Architecture](../architecture.md) · [Custom teams](../custom-teams.md) · [Providers](../llm-providers.md).

Teacher endpoint https://api1.hkgai.net/v1/chat/completions, t2_hkgai-v3_fp8_1m_e7, local .env. Two batches: 37 real HTTP requests, approximately 32.88 seconds. Costs/tokens not collected.

## Results

| Scenario | Result | Evidence |
| --- | --- | --- |
| Decomposition | Pass | 4-node plan (3 Coders, 1 Verifier), real Docker word count, hard/model checks |
| Rejection | Pass | Real reject_task; handler not run; downstream cancelled; independent branch completed |
| Help | Pass | request_help, real Researcher advice, then Coder accept/execute |
| Proactive delegation | Pass | Authorized Researcher child executed and returned; parent continued |
| Budget exhaustion | Pass | Real send_message exhausted one-round budget without handler execution |
| Failure propagation | Pass | Accepted task with injected handler failure; downstream CANCELLED, independent analysis SUCCEEDED |

First report: runs/hkgai-validation-3c0ca870f74643b38efbea408b09a75f/report.json, 32 requests. First four passed; global request exhaustion left the last two FAILED without effective coverage.

Supplement: runs/hkgai-validation-4d93c88f65f5486398a82f65e1f101d7/report.json, 5 requests for the last two, both passed. Combined coverage is not a single all-six-pass run.

Reports save sanitized prompts/responses/durations/state/assertions; summary.md lists each batch. runs is ignored; selectively transfer evidence, never .env.

## Scope and findings

Directed integration: system prompts specified actions/scenarios to reach branches deterministically, but all responses were real HKGAI. Failure propagation used explicit handler injection. This proves real responses pass parsers/authorization/budgets/scheduling, not autonomous optimal choices on unknown tasks or formal test-set quality.

Decomposition used real Docker/files. Other scenarios mainly tested messages/states with real-model text-analysis handlers (except the injected failure), not all tool capabilities.

The historical Coder handler attempted the whole task per node, duplicating delivery when the model created 3 Coders. Later node-specific inputs/outputs/criteria fix this; see [newer heap verification](../agent-verification.md). Keep original results tied to their version.

## Rerun

```powershell
python -m src.cli.verify_hkgai --max-requests 48
python -m src.cli.verify_hkgai --cases budget failure --max-requests 8
```

This is explicit paid network testing, not default unittest. Every rerun creates a fresh report, not overwrites. Default cap 48 requests and this test wrapper's 30-second per-request timeout.
