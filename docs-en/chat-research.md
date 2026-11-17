# Automatic web research in chat

> English counterpart of [the source document](chat-research.md). Documentation review: 2026-11-18. This translation follows the current source document; implementation, regression results, real acceptance and merge status are separate claims.
> Navigation: [Index](../docs/README.md) · [Architecture](architecture.md) · [Custom teams](custom-teams.md) · [Providers](llm-providers.md).

The selected model may choose web_search/fetch_url/final within controlled budgets and citation rules. A Researcher job title alone does not grant this tool loop.

```bash
python -m src.cli.app chat
```

No /search or task JSON is needed:
- Explain a min-heap → answer, stable knowledge directly.
- Today's Shanghai weather → research, search/fetch then answer with actual sources.
- Implement and test a Python min-heap → task, Graph execution/verification.
- Research today's Shanghai weather and produce weather.md → task with needs_research=true, sources.md plus document artifacts.
- Missing essential non-inferable information → clarify. Later messages can reuse conversational location context.

## Loop and audit

assistant routes intent. research.ResearchLoop permits only web_search, fetch_url and final, reusing role 2 WebTools without file, Git or approval privileges. CLI callbacks show query, success/failure, source count and duration.

Each research turn allows **3 network-tool calls**, shared between search/fetch; failures count. Graph tasks retain their own node budgets, not this chat limit. There is no automatic search-engine fallback or network retry; redirects are internal HTTP behavior of a fetch. Model selection/format repair totals at most 7 steps; connection failure ends the loop. Bing RSS is default; duckduckgo remains available. Search relevance/availability depends on the service.

Log the query before calling, then results, sources, errors and final answer:

```text
runs/chats/<会话ID>/research/<检索ID>.json
```

Records are ignored local runtime data. Queries and excerpts are sent to the configured model and saved locally (the historical runs below used HKGAI). Interrupted research is not replayed automatically. /clear removes context, not saved audits.

## Sources and dates

Citations must be valid selected URLs from successful search/fetch in this turn; unseen links and duplicate JSON fields are rejected. Labels distinguish search snippets from fetched pages. Page content is evidence, not tool policy. HTTP(S) only; DNS/redirect checks reject local/private targets and URL credentials.

Runtime supplies Asia/Shanghai time. Location-and-date questions require evidence containing the location and absolute date (ISO, slash date or Chinese date); “today”, a day number or retrieval timestamp is insufficient. Unselected candidates are not dumped on evidence failure. Exact validated evidence_quotes may retain relevant facts while stating that the requested date is unconfirmed. Text matching is conservative, not complete fact verification; access time is not publication time.

Trusted local DNS proxies mapping public domains to Fake-IP 198.18.0.0/15 may opt into AGENTLAB_WEB_ALLOW_FAKE_IP=1. Default off. This permits that range for domain resolution only, not direct IP URLs or other private networks.

## Reports

Report requests call start_run, not a hidden chat search followed by untracked text. The application declares sources.md and source-validation criteria. A network-authorized Coder produces evidence; downstream Coder directly depends on and reads it; Verifier checks sources, location, date and limitations. Researcher does not gain a new tool loop.

Preserve task/search failures and insufficient evidence; a plan is not execution success. Natural-language push of an existing workspace was outside this version; Graph Git actions retain approval/recovery.

## Tests and real acceptance

```bash
python -m unittest tests.test_research -v
python -m unittest discover -s tests -v
```

Historical research checks: 23 tests without HKGAI/public internet, including CLI routing, citation/date validation, budgets, errors, forbidden tools, RSS, proxy settings and real Graph/ToolExecutor source handoff. The corresponding full suite passed 240 tests, including Docker/approval regressions.

### Real HKGAI, 2026-11-13 (Beijing time)

See [chat-research.json](../docs/evidence/chat-research.json); real searches were not simulated.

- Shanghai weather, session 1fe0d8548b0044ec8d7db3885e1a1e89: Chinese search, English search and weather-page fetch used all 3 calls successfully. Results were irrelevant or lacked the exact date; the answer reported insufficient evidence, not confirmed values. Audit: research/2873fefa3b3143729aa5d90191473faa.json.
- Follow-up requesting weather.md reused Shanghai from that session and launched 8c27017563e84a69b46834235b3c5bb5. Researcher, research Coder, report Coder and Verifier succeeded, zero revisions, about 265.11 seconds.
- Research Coder performed 2 searches and 2 fetches (China Weather/QWeather), produced sources.md; report Coder read it to create weather.md; independent verification passed. Both files are in the run root.
- Timeouts, empty responses and irrelevant searches were retained. This established routing, real calls, source audit and evidence-insufficiency handling, not reliable confirmation of current weather.

### Fixing link-only answers, 2026-11-13

The Hong Kong case exposed successful Bing RSS returning irrelevant Netflix results; failed weather fetches then caused the old fallback to list all candidates without an answer or SSL/403 explanation.

Changes:
- Ask for a concrete answer and data-update time before supporting sources. Search results remain candidates; missing location is flagged in logs/observations.
- Filter location-irrelevant citations and require body links to belong to final sources. Explain missing information and actual network errors instead of dumping links.
- Validate evidence_quotes verbatim, retaining useful partial facts while marking dates unconfirmed; do not present old data as current.
- Suggest reachable Hong Kong/Shanghai alternatives, including QWeather after HKO failure, within 3 calls; never disable SSL checks or bypass 403.

Real retest “today's Hong Kong weather”, session 3db5ef45c4074998864606e5ddc18129: one search and one QWeather fetch. The answer reported the page's 2026-11-13 00:02 observation (cloudy, about 23.1°C, 77% humidity, easterly force 3) and forecast, citing only the relevant source. Irrelevant candidates were omitted.

[Evidence](../docs/evidence/hong-kong-weather-answer.json) validates that run, not perpetual third-party availability or a server-side Bing fix. New regressions cover Netflix → SSL → 403, alternative weather sources, partial evidence, fabricated quotes and irrelevant body links. Historical final results: 23 research / 240 full-suite tests passed.
