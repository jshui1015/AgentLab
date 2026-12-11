# Expanded conversational acceptance — 2026-12-08

Baseline frozen at `624add2` on `conversation-interaction`. No remote push.

## Results

- Regression: 92 checks, 87 passed, 5 skipped.
- Real DeepSeek labeled routing: 11/11; zero wrong targets and zero unnecessary clarifications in this fixed set.
- Three real discussion → revision → execution sequences passed: software, document, data analysis.
- Mixed progress + change: actual initial run and automatic continuation both succeeded; original guide sections and requested troubleshooting section present.
- Restart: clarification answered in a separate Python process; no Graph before authorization, resumed task succeeded.
- Fixed requirement checks: 22/22. These checks validate selected requirements, not general semantic correctness.

| Scenario | Run | Workflow |
|---|---|---|
| software | `8b1fe7bdc9234ca5a3afad1bef73943e` | SUCCEEDED |
| document | `99f93502474848c392f79506ee651e0e` | SUCCEEDED |
| analysis | `fed08a1ace244ee28a7e52fc999ec5dd` | SUCCEEDED |
| mixed original | `e364784d09654aa0aca2d3d8731bcb18` | SUCCEEDED |
| mixed continuation | `c5c7d3b3f12147fd8377474141ee8889` | SUCCEEDED |
| restart | `f5c1e6c43f8145bf8502e3e7ddd46e23` | SUCCEEDED |

## Changes

Progress and queued changes follow the user's language. Internal node IDs and raw errors stay in folded details. Document links use the existing workspace preview/download protocol with both run ID and filename. Web delivery still requires verified functional entry links.

An English-input/Chinese-question mismatch was found in the first restart trial. The router now sends mismatched clarification output through its bounded repair path. The original evidence is retained; the second real trial returned an English question and completed successfully.

## Interpretation and limits

Semantic routing, execution state, and artifact validation are reported separately in the JSON. A successful Graph is not treated as an independent oracle. Sales totals were inspected against the supplied four-record dataset; document requirements were checked in final files. The earlier real browser pair covers web creation and upgrade. New document navigation is covered by protocol regression, not a fresh browser click test.

Failure retry and two-delivery target correction were covered by real API routing with fixed candidates and deterministic recovery tests. This batch did not induce a new full Graph failure solely for demonstration. Metrics apply to the fixed acceptance set; they do not establish a general zero-error rate or stable performance improvement.

See `evidence/conversation-expanded-summary-20261208.json` for measured reply/routing times, individual checks, runtime validation summaries, and source records. Five optional tests were skipped; Gradio event-loop ResourceWarnings remain.
