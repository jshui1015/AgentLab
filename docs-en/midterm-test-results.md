# Midterm Test Results

> **Result scope (reviewed 2026-11-18):** This report preserves reference midterm runs and failures; it does not claim that all tasks were rerun on the current checkout. See the [documentation index](README.md).

## Scope

The [course midterm package](../Mid_Test/README.md) defines three teams and two tasks per team. This report selects one successful same-group pair per scenario from the saved AgentLab runs. Each pair used the original course role setup and entered tasks as natural-language group messages. The results reflect saved execution records from real DeepSeek runs. The selected software Task 1 message starts partway through the original prompt but retains the core booking request. Other runs were checked separately when diagnosing later failures.

## Results by task

| Scenario and task | Elapsed | Active | Human wait | Successful nodes | Revisions | Deliverables |
|---|---:|---:|---:|---:|---:|---|
| Software 1 · Meeting-room booking | 86.04 s | 69.75 s | 16.21 s | 4/4 | 0 | Flask/SQLite app, template, dependencies and README |
| Software 2 · Room-usage dashboard | 105.10 s | 100.53 s | 4.53 s | 3/3 | 0 | Extended app, dashboard template and assets, dependencies and README |
| Newsroom 1 · HKUST campus AI news | 75.99 s | 75.99 s | 0.00 s | 5/5 | 0 | `news_report.md`, `channel_pack.txt`, `sources.md` |
| Newsroom 2 · AI-writing detector fact-check | 67.26 s | 67.26 s | 0.00 s | 3/3 | 0 | `ai_detector_fact_check.md`, `sources.md` |
| Fund 1 · Simulated US investment proposal | 68.61 s | 68.61 s | 0.00 s | 3/3 | 1 | `proposal.md` |
| Fund 2 · Semiconductor industry outlook | 218.84 s | 218.84 s | 0.00 s | 4/4 | 0 | `semiconductor_deck.html`, `sources.md`, `deck_summary.md` |

The selected runs achieved **6/6 task completions and 22/22 successful nodes**. These are results for the six reference runs. They do not estimate the success rate across all attempts. Durations use the persisted Graph metrics. Questions answered before the Graph starts do not appear in Graph human-wait time. Elapsed time can also include time outside both active execution and recorded human wait.

## What was verified

- **Software team.** Task 1 delivered a Flask booking application backed by SQLite. Task 2 linked directly to the verified Task 1 run and reused its files. Its QA record reports 11 tests with a temporary SQLite database, covering date-range filtering, utilization and cancellation figures, empty data, invalid dates and the preserved booking routes. This record verifies server responses and static assets. It does not establish that QA clicked through the dashboard in a browser.
- **Newsroom.** Task 1 chose a dated HKUST AI announcement and delivered the story, channel variants and evidence. The Fact Checker recorded that the article's key claims were checked against a fetched primary source. Task 2 produced a separate evidence-based article about the reliability of AI-writing detectors after a human clarification about scope and format.
- **Fund team.** Task 1 gathered evidence for a simulated proposal, asked for human input and used one revision before acceptance. The allocation checks appear in the report. Task 2 delivered a 13-slide offline HTML presentation, a source log and a summary. The saved Risk Manager review checked navigation controls, keyboard handling and self-contained assets.

## Later failures and their implications

| Observed failure | What the record shows |
|---|---|
| News planning repeatedly requested links | Four clarification replies were saved and no child task was launched in group `472cf2f4544a42d993b6db3cf4da38ed`. A focused regression now covers starting research when the user delegates source discovery and preserving the approval-before-drafting condition. |
| Parallel news nodes hit a database lock | Run `85b2b1c25c734b3f81012c4601c97904` collected evidence but the writing node failed with `database is locked`. Concurrent approval-database initialization was reproduced separately. The fix initializes the database before workers start, and the concurrent write test passed 15 consecutive times. |
| News run used a team without web tools | Run `e46a44cd763245cf814898b84cb6da45` assigned evidence collection to the Documentation team's writer, whose settings lack web tools. Planning now checks that a web-enabled actor can produce the evidence. Use the Newsroom role setup for an equivalent retest. |
| Dashboard continuation hit API billing | Run `be2f53655ae2415fbd117a5ad48eddf5` inherited the verified booking files and read `previous/app.py`. DeepSeek then returned HTTP 402 for insufficient balance, and development and downstream verification stopped. |

The reference runs and the targeted regression checks demonstrate specific paths. A fresh six-task DeepSeek rerun on the current revision has not been verified for this report.

## Reference run IDs

| Scenario | Same-group ID | Task 1 run ID | Task 2 run ID |
|---|---|---|---|
| Software | `cc785282d40640788b2fc583d1fec711` | `27027b43197042a4992c800ca979f553` | `f4a23f177b7f40de8a69d37f0129571a` |
| Newsroom | `de964a9a83db482b925b1bf9cb102808` | `959589bb41c54a34a250dfbd90da0f66` | `7d81fc0e56ad49edb24f3d132bf2143c` |
| Fund | `ef26d624fa8e473ca4dd7739ece546f9` | `50576913d3d34594a1037c2698aa54cb` | `3324f9b15682423289754c0c75b658c7` |

From the repository root, run `python -m src.cli.app status --run-id RUN_ID` for node results and `python -m src.cli.app metrics --run-id RUN_ID` for timings. Each local run directory contains the machine-readable `graph.json` and its deliverables. These local records need to be present to reproduce the report's lookups.

## Shareable evidence / 可分享证据

The six reference runs are summarized in [redacted JSON evidence](../docs/evidence/midterm-reference-runs.json): statuses, timing, nodes, Python test summaries and SHA-256 digests of deliverables. It contains no user messages, model replies, approval parameters, raw Graph report or file content. Ignored `runs/` remains local; the digest summary is not a resumable checkpoint or a fresh six-task rerun.

## Archived published deliverables

All 20 published files from the six reference runs are saved under their run IDs in the [deliverable archive](../docs/evidence/midterm-deliverables/README.md). Paths and SHA-256 checksums are in the [redacted manifest](../docs/evidence/midterm-reference-runs.json). These selected outputs are not raw conversations, resumable checkpoints or fresh verification of generated code and factual claims.
