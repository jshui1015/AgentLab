# Proactive clarification during Coder execution

> English counterpart of [the source document](coder-clarification.md). Documentation review: 2026-11-18. This translation follows the current source document; implementation, regression results, real acceptance and merge status are separate claims.
> Navigation: [Index](../docs/README.md) · [Architecture](architecture.md) · [Custom teams](custom-teams.md) · [Providers](llm-providers.md).

request_clarification pauses the Coder tool loop. The shared application layer connects answers/approvals to the human service; resume retains node, member and attempt.

When task/input files cannot resolve a choice materially affecting delivery, Coder may emit:

```json
{"name":"request_clarification","arguments":{"question":"销量相同时按名称还是原始顺序排序？"}}
```

question must be the sole argument and a nonempty string. The loop calls HumanApprovalService; ordinary tools still use ToolExecutor. Questions embedded in files/web pages do not grant access. Clarification should follow actual delivery needs.

The first question enters WAITING_HUMAN and saves request ID, original action, model history, workspace and attempt, then exits normally.

```bash
python -m src.cli.app requests --run-id <运行ID>
python -m src.cli.app answer --run-id <运行ID> --request-id <请求ID> --text "销量相同时按品类名称排序"
python -m src.cli.app resume --run-id <运行ID>
```

Before an answer, resume waits on the same request without more tool steps/attempts. After an answer, validate type, task, node, Agent, attempt and question. Only ANSWERED with nonempty response becomes successful ToolResult for the original Coder. Completion consumes one step, records ANSWERED and clears pending. Terminal resume does not rerun Coder or redeliver. Identity/question/state anomalies stop execution.

Scope: proactive Coder questions only, not new Supervisor/Researcher clarification actions.

`python -m unittest tests.test_graph_clarification -v` substitutes the model but uses real CLI/Graph/SQLite/ToolExecutor across processes: read sales, pause on tied totals, retain pending state, answer via CLI, resume in the same attempt and generate name-sorted report.md. Input is read once, clarification completes once, terminal resume does not redeliver. Invalid arguments and identity/state tampering are rejected. This automated test does not call real HKGAI.

That round added 3 passing tests with parameter/tampering subcases. Full discovery ran 263 tests with 6 Docker-related failures; a probe reported WSL Docker Desktop integration unavailable. Clarification tests themselves passed without Docker/API.

## Verifier repair and real HKGAI acceptance

Document verification permits read/conclusion actions with actual input/output and answered-clarification evidence supplied by runtime. Code delivery still requires independent tests on a copy in real Docker. HKGAI's JSON object mode was verified and Verifier uses complete_json; Python validates fields, grants and test results. Format/action errors allow two repairs, stopping on a third failure. The historical adapter stopped on connection/empty/truncated responses rather than blind retries; current controlled retry rules are described separately.

Real negotiation also confused its action list with execution tools and rejected clarification tasks. The prompt now explains that Coder first accepts, then reads inputs and uses request_clarification during execution.

Real run 052c302e7507443f980c401e5dd13b09 succeeded: question/pause/exit, unanswered resume, CLI answer, new-process continuation in the original attempt, and local/final verification. Report order: books 7, stationery 7, food 6. Prior tool events were retained; the answer delivered once; terminal resume added no execution events. A separate real HKGAI code Verifier authored boundary tests and passed them in Docker.

Evidence: [successful chain](../docs/evidence/real-hkgai-verifier-fixed.json), [document retest](../docs/evidence/real-hkgai-verifier-document-fix.json), [code retest](../docs/evidence/real-hkgai-verifier-code-fix.json). Final deterministic regression: 266 passed, recorded separately from real-model acceptance.
