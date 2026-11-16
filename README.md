# AgentLab

AgentLab is a multi-agent collaboration system built for the NLP course. It uses HKGAI for model decisions, Python for orchestration, Docker for isolated execution, and a CLI and Gradio for interaction.

## Quick start

Install Git, Conda, and Docker. Run these commands from the repository root:

```bash
conda create -n agentlab python=3.13 -y
conda activate agentlab
docker pull python:3.13-slim
python -m unittest discover -s tests -v
```

For a scripted model smoke test, run `python -m src.cli.main --agent json-mock`. The model is simulated and Python execution uses Docker.

For course runs, copy `.env.example` to `.env` and fill in the assigned HKGAI credentials:

```dotenv
AI_REVIEW_BASE_URL=https://api1.hkgai.net/v1
AI_REVIEW_API_KEY=<your-assigned-key>
AI_REVIEW_MODEL=t2_hkgai-v3_fp8_1m_e7
```

Keep the key in the local environment or ignored `.env` file. Real runs consume API quota. The older adapters remain available for historical tests.

## Run AgentLab

```bash
python -m src.cli.app chat
python -m src.cli.app run --task tasks/fibonacci.json
python -m src.cli.app run --task tasks/python_heap.json --workers 2 --max-revisions 1
```

Use `python -m src.cli.app --help` for the command list.

Install the optional browser interface with `python -m pip install -r requirements.txt`, then run `python -m src.ui.gradio_app`. Open the local address printed in the terminal. The default port is 7860. See the [Gradio guide](docs/gradio-ui.md).

### Example requests

- Implement quicksort in Python and write and run unit tests.
- Compare Dijkstra and Bellman–Ford for graphs with negative edges. Use the analysis to implement a shortest-path module and test reachable negative cycles, unreachable negative cycles, and unreachable vertices.
- Upload a UTF-8 sales text file, then ask AgentLab to summarize sales by category and save `report.md`.

## Current architecture

```mermaid
flowchart TD
    UI["Gradio or Python CLI"] --> App["Shared application layer"]
    App --> Plan["Task specification and planning"]
    Plan --> Graph["Graph scheduler"]
    Plan --> Model["HKGAI"]
    Graph --> Agents["Researcher, Coder, Verifier"]
    Agents --> Model
    Agents --> Tools["ToolExecutor and runtime policy"]
    Tools --> Sandbox["Scoped workspace and Docker"]
    Tools --> Services["Web and Git tools"]
    Tools --> HITL["Human requests and approvals"]
    HITL --> App
    Graph --> State["SQLite checkpoints, graph reports, and run events"]
    HITL --> State
    Graph --> Output["Verified deliverables"]
    Output --> App
```

| Layer | Current responsibilities |
| --- | --- |
| Interaction and application | Gradio and CLI reuse task lifecycle, chat, human requests, metrics, and workspace services. Chat routes ordinary questions, live research, and executable tasks. |
| Planning and orchestration | The Supervisor plans model-routed tasks. The scheduler manages dependencies, permissioned delegation, private and group messages, and bounded parallelism. |
| Task roles | Researcher supplies analysis to dependent nodes when assigned. Coders implement and test declared artifacts. An independent Verifier checks the final result. |
| Tool execution | ToolExecutor validates tool permissions and arguments. Python runs in Docker against a scoped snapshot. File, web, and Git actions use their own tool adapters. |
| Persistence | Run checkpoints track graph state and events. Human request and execution records support approval and safe resume. Verified outputs are published to the run directory. |

## Task workflow

1. **Submit a request.** Chat extracts the goal, deliverables, inputs, and collaboration constraints. The CLI can also load a task JSON directly. Uploaded or explicitly authorized inputs are copied before execution.
2. **Plan the work.** Eligible self-contained Python tasks use a deterministic short plan with one Coder and one independent Verifier. Other tasks use HKGAI model planning. The runtime validates roles, dependencies, and file ownership before running nodes. Eligible invalid model plans get one repair attempt.
3. **Run ready nodes.** A node runs after its dependencies succeed. Independent nodes can run concurrently within the worker limit. Downstream nodes receive declared artifacts and relevant upstream findings. The model-planned flow supports task negotiation and delegation within runtime limits.
4. **Handle human intervention.** A clarification or required approval pauses the affected execution. The runtime saves the request and continuation. On resume, it checks the saved action against the current target and execution record. Uncertain operations require manual review before retry.
5. **Verify and revise.** The Verifier checks the requirements against the delivered files and runs independent Python tests for code tasks. A failed acceptance check can trigger bounded rework. The affected results are invalidated and verified again.
6. **Publish and inspect.** Successful runs publish verified deliverables. The graph report and metrics expose node attempts, revisions, total elapsed time, active execution time, and time spent waiting for human input.

## Inspect, approve, and resume

Replace `RUN_ID` and `REQUEST_ID` with the identifiers shown by the system.

```bash
python -m src.cli.app status --run-id RUN_ID
python -m src.cli.app metrics --run-id RUN_ID
python -m src.cli.app requests --run-id RUN_ID
python -m src.cli.app approve --run-id RUN_ID --request-id REQUEST_ID
python -m src.cli.app resume --run-id RUN_ID
```

CLI decisions are saved before resuming. The Gradio interface can submit a decision and continue in one action. Resume uses the saved plan and a safe checkpoint. Operations with an uncertain result require review before retry. Runs store a graph report, a SQLite checkpoint, and accepted deliverables under `runs/<run-id>/`.

Metrics distinguish total elapsed time, active execution, and human waiting. The subtask table reports each node's final state and attempt count. Track aggregate completion separately from elapsed-time comparisons.

## Repository guide

| Path | Responsibility |
| --- | --- |
| `src/application/` | Chat, task lifecycle, human requests, uploads, and workspace preview |
| `src/orchestration/` | Task graphs, planning, negotiation, routing, checkpoints, and run events |
| `src/tools/`, `src/sandbox/`, `src/hitl/` | Tool execution, isolated workspaces, Docker, and approval persistence |
| `src/evaluation/` | Independent verification and artifact checks |
| `src/cli/`, `src/ui/` | Command line and Gradio |
| `tasks/`, `tests/`, `docs/` | Example tasks, regression tests, and reference material |

## Reference material

- [CLI commands](docs/cli.md) and [HKGAI setup](docs/hkgai.md)
- [Task graphs](docs/graph.md), [short plans and parallelism](docs/graph-performance.md), and [independent verification](docs/agent-verification.md)
- [Human requests](docs/human-requests.md), [approval policy](docs/runtime-approval-policy.md), and [checkpoint recovery](docs/checkpoints.md)
- [Chat file inputs](docs/chat-inputs.md), [web research](docs/chat-research.md), and [run metrics](docs/run-events-metrics.md)
- [Structured planning evidence](docs/evidence/structured-planning-real.json) and [intent extraction evidence](docs/evidence/structured-intent-real.json)

Some reference notes are in Chinese and describe earlier iterations. Historical test evidence applies to the recorded run and configuration.

## Configure web search

Chat and Graph share the same search settings. Set `AGENTLAB_SEARCH_PROVIDER` in
`.env` to `bing` (default), `duckduckgo`, `wikipedia`, or `http_json`.
Wikipedia provides keyless discovery of encyclopedia articles. It does not index the general web or verify live business details.

For `http_json`, set `AGENTLAB_SEARCH_BASE_URL` to the full HTTPS search endpoint
and `AGENTLAB_SEARCH_API_KEY` to its Bearer token. The endpoint must accept
`GET ?q=QUERY&limit=N` and return
`{"results":[{"title":"Example","url":"https://example.org","snippet":"Summary"}]}`.
Services with a different API contract need an adapter or a compatible gateway.
Restart the UI after changing configuration. The search credential is separate
from the HKGAI key and is sent only to the configured search endpoint.
