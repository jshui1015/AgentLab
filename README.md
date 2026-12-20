# AgentLab

AgentLab is a multi-agent collaboration system built for the NLP course. The current model provider is **DeepSeek**. Python handles orchestration, Docker provides isolated execution, and CLI and Gradio share the same application layer.

**Team roles are user-configurable, not fixed to a four-agent roster.** Customize member IDs, job titles, role prompts and permitted tools, then run the team through the existing Graph workflow. HKGAI remains available as an alternative provider through `LLM_PROVIDER`.

## Quick start

Install Git, Conda, and Docker. Run these commands from the repository root:

```bash
conda create -n agentlab python=3.13 -y
conda activate agentlab
docker pull python:3.13-slim
python -m unittest discover -s tests -v
```

For a scripted model smoke test, run `python -m src.cli.main --agent json-mock`. The model is simulated and Python execution uses Docker.

For the current DeepSeek setup, copy `.env.example` to `.env`, set `LLM_PROVIDER=deepseek`, and fill in your account configuration:

```dotenv
LLM_PROVIDER=deepseek
LLM_BASE_URL=https://api.deepseek.com
LLM_MODEL=<model-ID-available-to-your-account>
LLM_API_KEY=<your-local-DeepSeek-key>
```

Keep the key in the local environment or ignored `.env` file; never commit it. Real runs consume API quota. Keep the original `AI_REVIEW_*` settings alongside `LLM_*` if you need HKGAI: change `LLM_PROVIDER` to `hkgai` and restart Gradio. Chat, planning, development and independent QA use the selected provider. Resume unfinished runs with their original provider. See [provider configuration](docs/llm-providers.md).

## Run AgentLab

### macOS launcher

Double-click **AgentLab.app** in the repository root to open the local UI. Double-click again to reuse the running server. For a desktop shortcut, create a Finder alias.

To build from source, install the Xcode Command Line Tools and double-click [build.command](scripts/macos/build.command) in Finder. The app checks for the local Python environment and Gradio. With Python 3.13 installed, it can create the project’s `.venv` and install the packages from `requirements.txt` after confirmation. It leaves an incomplete existing environment in place for manual repair.

The launcher reads the project's `.env`. Use **AgentLab → 配置 DeepSeek** in the menu bar to enter a session-only key. Closing the browser leaves the server running. Choose **停止服务并退出** to stop it.

Open **Environment** in the sidebar to check model configuration, Docker and both sandbox images. Image downloads require an explicit click. **Applications** lists saved deployments and lets you check, start, stop or restart a selected version.

Open **Test reports** at the top of the page to search FinalTest, Mid_Test, other evaluation notes and completed local runs. Filter by delivery status, preview a report and download its standalone HTML.

To share a conversation, open it in **Recent chats**. Under **Export conversation**, choose **Prepare export** and then **Download conversation ZIP**. The ZIP contains an offline HTML transcript and JSON records. Review both files for sensitive text before sharing. [Report and export details](docs-en/gradio-ui.md#reports-and-conversation-exports).

For a completed chat, open **Team & replay**. Download **Run report** for a standalone HTML summary and timeline. **Verified ZIP** includes that report and the checked outputs when verification and file integrity checks pass. Review the files before sharing them.

### Command line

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

## Documentation and status

[Conversation interaction changes and validation](docs-en/conversation-interaction.md) describe the current branch, real-model examples, browser findings and remaining boundaries.

[English documentation](docs-en/README.md) · [中文文档](docs/README.md) · [Architecture](docs/architecture.md) · [Custom teams](docs/custom-teams.md) · [Providers](docs/llm-providers.md). The documentation reflects the current checkout.

- [UI and CLI User Guide](docs/ui-cli-user-guide.md) covers setup, role import, group tasks, approvals, and access to deliverables.
- [Test Results Summary](docs-en/test-results-summary.md) covers real-model runs, memory comparisons, browser checks, and outstanding results.
- [Midterm Test Results](docs/midterm-test-results.md) records the run IDs, timings, verified deliverables, and later failures from that evaluation round.

### Midterm results

**All 6 course tasks and 22 subtasks passed** across three reference pairs of real DeepSeek runs. Each team completed both tasks in the same group chat. The software team extended its verified booking system with a dashboard, the newsroom delivered a campus AI story and an independent fact-check, and the fund team delivered a simulated investment proposal and an offline HTML slide deck.

These figures cover the six reference runs documented above. On the current checkout, real DeepSeek reruns have passed for all 6 tasks (21/21 subtasks) across Fund (2/2), Software (2/2, with local Docker deployment and in-place volume upgrade), and Newsroom (2/2); see [Routing & Software Stability Report (2026-12-11)](docs/runtime-routing-and-software-stability-20261211.md).

## User-configurable group roles

You choose the team composition and each member’s identity, job title, instructions and allowed tools. Business roles such as technical lead, analyst, developer, reporter or editor map to the existing runtime roles; they do not require a new execution engine. Multiple distinct members may share the same runtime role without sharing their execution identity.

Upload a **Markdown (`.md`) role initialization file or a JSON (`.json`) roster** in Gradio. To create a custom JSON team from the CLI, run `python -m src.cli.app create-scenario --config tasks/my-team.json`. A roster supports 3–9 agents excluding the human: exactly one supervisor, one verifier and at least one coder. Each member has a unique ID, title, prompt and runtime role; multiple distinct members can use the same coder implementation. Tools stay within role limits and runtime approval policies. Course Markdown import uses existing supported roster mappings.

Team size, task-node count and parallelism are distinct. A custom-team plan must assign every non-supervisor member to an initial execution node, so 3–9 members produce 2–8 initial nodes. Runtime delegation may add bounded child nodes, while only dependency-independent and workspace-isolated nodes run in parallel. See [custom teams](docs/custom-teams.md).

### Start a custom team

1. In Gradio, choose **Custom roles**, upload a role `.md` or team `.json` file, and select **Import roles and start chat**.
2. Submit the task in natural language. The configured team plans and executes it through Graph.
3. Handle clarifications and approvals in the task panel; inspect the verified deliverables in Workspace.

Alternatively, use the CLI:

```bash
python -m src.cli.app create-scenario --config docs/examples/custom-team.json
python -m src.cli.app send --run-id GROUP_ID --conversation CONVERSATION_ID --start-task --text "Analyze the requirements, implement the solution, and independently test it"
```

For a supported course Markdown roster, use:

```bash
python -m src.cli.app create-scenario --roles-file "path/to/01_role_initialization.md"
```

Replace the file path with your role file. **Markdown currently uses the supported course roster and role-prompt format; arbitrary Markdown prose or an arbitrary custom roster is not automatically parsed.** Use JSON for freely configured member IDs, runtime roles and tool grants. Role files belong in **Role Initialization**, not the ordinary task attachment area.

Replace `GROUP_ID` and `CONVERSATION_ID` with the values printed by the creation command. Names and instructions are configurable; runtime permissions, approvals, workspace isolation and independent verification still apply.

## Current architecture

This is a condensed view of the [authoritative architecture description](docs-en/architecture.md); the [Chinese version](docs/architecture.md) documents the same layers and limits.

```mermaid
flowchart TD
    CLI["CLI"] --> APP["Shared application layer"]
    UI["Gradio"] --> APP
    APP --> CHAT["Natural-language chat and custom teams"]
    APP --> JSON["Saved task JSON"]
    JSON --> RUN["Start Graph run"]
    CHAT --> DIRECT["Direct answer, clarification, or web research"]
    CHAT --> RUN
    RUN --> GRAPH["Graph planning and dependency scheduling"]
    GRAPH --> TEAM["Agent execution and independent verification"]
    TEAM --> MODEL["DeepSeek or HKGAI"]
    TEAM --> TOOLS["ToolExecutor: files, web, Git, and Docker"]
    TOOLS --> HUMAN["Human approval"]
    HUMAN --> APP
    GRAPH <--> STATE["SQLite checkpoints and run events"]
    GRAPH <-->|"Retrieve and record outcomes"| MEMORY["Agent-scoped SQLite experiences"]
    GRAPH --> OUTPUT["Verified deliverables and run metrics"]
```

Personal chat, saved JSON tasks and custom-team group messages share the application/Graph path; ordinary answers and controlled research do not require a task Graph. A group chat can launch multiple linked child runs. Member identity is separate from execution role, and only independent, workspace-isolated nodes run in parallel. Natural-language chat tasks enable Agent-scoped SQLite memory by default. Agents retrieve relevant experience and record outcomes and review feedback for later runs. Saved task files keep their configured memory mode. Gradio offers a collapsed **Memory Lab** for explicit on/off comparisons and replay. See the [memory implementation](docs-en/role3-memory.md) and [development record](docs/ROLE3_DEVELOPMENT.md).

For objective memory-on/off measurement, [memory-ab-v1](benchmarks/memory_ab/v1/README.md) supplies 24 test cases, 8 separate training fixtures, curated training lessons, host-only answer keys and a paired runner with CSV/JSON summaries. The runner defaults to planning without API calls; real testing requires an explicit execution flag and batch budget.

### Runtime roles

| Role | Responsibility and output |
|---|---|
| `supervisor` | Coordinates the team, plans or proposes task assignments, and handles delegation. The scheduler validates the plan and enforces runtime limits. |
| `researcher` | Analyzes requirements, compares approaches, and recommends interfaces or checks. It returns findings in `feedback` for dependent nodes. The built-in role has no web or file tools. |
| `coder` | Runs authorized tools and produces declared files such as code, reports, or source logs. A reporter can use this runtime role with web permissions. |
| `verifier` | Independently checks deliverables against acceptance criteria. It runs tests where required and returns a verdict or feedback that can trigger rework. |

Custom team roles retain their own identity, instructions, and tool permissions. Their runtime role selects the execution path.

## Agent memory

For reviewed document conventions and optional offline multilingual E5 retrieval, see the [memory configuration and test guide](docs/memory-hybrid.md).

- Natural-language tasks launched from CLI or Gradio chat enable memory by default. Each Agent retrieves relevant experience by its ID and execution role, then saves outcomes and verification feedback for future tasks. Ordinary questions use the conversation context.
- Saved task JSON can set `"memory_mode": "on"` or `"memory_mode": "off"`. Open **Memory Lab** in Gradio to compare both modes with isolated databases or replay a saved experiment. See [memory implementation](docs-en/role3-memory.md) and [test results](docs-en/test-results-summary.md).

## Web search and source verification

- `web_search` discovers pages and returns links and snippets. `fetch_url` retrieves readable page content so the Agent can check dates, claims, and source coverage.
- Chat can answer current-information questions through its research workflow. For a task that produces a report, the Graph assigns evidence collection to a role with web permissions. Downstream Agents receive the declared evidence files.
- Chat and Graph share the search backend. See [search configuration](#configure-web-search) and the [research workflow](docs-en/chat-research.md).

## Task workflow

1. **Start from chat or a saved task.** Use the default team or import roles in Gradio. Describe the goal and deliverables in plain language, or launch a task JSON from the CLI. Clarify missing requirements when needed. Authorized inputs are copied into the run.
2. **Continue earlier work when requested.** In a Gradio team chat, a follow-up can reuse a verified delivery from the same conversation as read-only input. If several deliveries match, identify the project or file. The CLI supports explicit continuation with `--continue-from`.
3. **Build and check the task graph.** Eligible self-contained Python tasks on the default team use one Coder and one independent Verifier. Other tasks use the configured model to plan. The runtime checks assignments, dependencies, and artifact ownership before starting. When memory is enabled, dynamic planning and Agent execution can retrieve relevant experience for the current actor. For tasks requiring online evidence, a web-enabled role must own the source log. If the user asks to approve a story idea before drafting, the first run delivers the evidence-backed proposal.
4. **Run ready nodes.** Independent nodes can run concurrently within the worker limit. When a node needs new sources, it uses `web_search` to discover them and `fetch_url` to retrieve readable evidence. Downstream nodes receive their declared inputs, such as `sources.md`, and relevant findings. Tool permissions govern file, web, Git, and Docker operations. Model-planned tasks can negotiate assignments and delegate within runtime limits.
5. **Pause and resume when needed.** The runtime checkpoints in-progress clarifications and approvals. Gradio saves the decision and attempts to resume automatically. The CLI saves the decision first and resumes with `resume`. The runtime checks the saved action and execution record before continuing.
6. **Verify and deliver.** The Verifier checks the deliverables and runs independent tests for code tasks. Failed checks can trigger bounded rework and re-verification of affected results. Successful runs publish verified files. With memory enabled, terminal runs save outcomes and review feedback as experiences for later tasks. The run report and metrics show node outcomes, attempts, revisions, total time, active time, and human wait.

See the [UI and CLI User Guide](docs/ui-cli-user-guide.md) for setup steps and command examples.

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
from the model API key and is sent only to the configured search endpoint.

## Execution observability

Graph runs record model requests, API tokens, agent attempts, tool calls, approval events and failures in a separate local database. Expand **Execution details** in Gradio or run `python -m src.cli.app trace --run-id <ID>`. Optional Langfuse OTLP export does not control execution or recovery. See [monitoring setup and semantics](docs-en/observability.md).

Runtime reliability, deployment contracts and current validation boundaries: [reliability report](docs-en/runtime-reliability.md).

Trace timing and adaptive monitoring measurements: [polling performance](docs-en/polling-performance.md).

Scoped test authorization reuse, external CLI/browser acceptance, paired model measurements and application upgrades: [runtime optimization](docs-en/runtime-optimization.md).
