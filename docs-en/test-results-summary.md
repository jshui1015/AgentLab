# AgentLab Test Results Summary

Reviewed 2026-11-18. See the [Chinese report](../docs/test-results-summary.md) for the detailed scope and source records.

## Midterm reference runs

Six selected DeepSeek runs completed all **6 tasks and 22 subtasks**. The software team delivered a booking system and dashboard. The newsroom delivered a campus AI story and a fact-check. The fund team delivered a simulated proposal and an offline slide deck. Each reference pair ran in the same group chat. [Midterm results](midterm-test-results.md)

> **2026-12-11 rerun update**: On the current checkout, real DeepSeek reruns passed all **6/6 tasks (21/21 subtasks)** across Fund, Software (with local Docker deployment and in-place volume upgrade), and Newsroom; see [Routing & Software Stability Report (2026-12-11)](runtime-routing-and-software-stability-20261211.md).

## Cross-task experience

A controlled first-draft defect triggered a real DeepSeek verification failure and rework. The Graph saved the concrete feedback as an experience. A later task in a separate conversation retrieved the experience, cited its source run, and applied the same Unicode comparison to new inputs. Both final outputs passed an independent host check. The later task explicitly requested memory use. [Experience loop](../docs/evidence/real-deepseek-memory-loop.md)

## Paired memory experiments

| Experiment | Memory off | Memory on | Observed result |
|---|---|---|---|
| Newsroom, 5 fixed-evidence pairs | 5/5 first drafts passed, mean active time 23.30 s | 5/5 first drafts passed, mean active time 29.02 s | On was faster in one pair and slower in four |
| Software, 5 pairs | 3/5 passed, one failed, one awaits a file-change approval | 4/5 passed, one failed | On was faster in the two pairs where both passed |
| Fund, 5 fixed-evidence pairs | Graph 5/5, browser navigation 3/5 | Graph 5/5, browser navigation 3/5 | On was slower in both pairs where both passed the browser check |
| Synthetic benchmark, 24 pairs | 9/24 fully correct published outputs | 11/24 fully correct published outputs | One repetition per case, with curated starting experiences |

Active time excludes human approval waits. Failed and pending runs are retained in the evidence. The experiments used different tasks and acceptance checks, so their rates and timings are reported separately. [Newsroom evidence](../docs/evidence/midtest-newsroom-fixed-evidence-ab.md) · [Software evidence](../docs/evidence/midtest-software-docker-memory-ab.md) · [Fund evidence](../docs/evidence/midtest-fund-fixed-evidence-speed-ab.md) · [Synthetic benchmark](../docs/evidence/memory-ab-real-20261118/README.md)

## Independent checks and limitations

- Both fourth-pair software deliveries rendered in Edge. Changing the date updated the room summary and four Canvas charts, including cancellation data. The empty range also rendered correctly. These checks ran after delivery and were excluded from Graph timings. [Browser evidence](../docs/evidence/midtest-software-docker-memory-ab.md)
- In five paired hidden-defect trials, the off group detected 5/15 defect cases and reported zero false positives. The on group detected 6/15 and reported nine false positives. Both selected the same checks and missed the cancelled-duration defect. [Hidden-defect results](../docs/evidence/midtest-qa-hidden-defects.md)
- Saved results establish that automatically recorded experience can be retrieved and reused. The current trials have not established consistent gains in speed or QA coverage. Reported failures include provider interruptions, invalid plans, budget limits, unsupported claims in delivery documentation, and browser navigation defects.
