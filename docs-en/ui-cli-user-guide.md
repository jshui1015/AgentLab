# AgentLab UI and CLI User Guide

> Reviewed 2026-11-18. This guide describes the current shared CLI/Gradio application path. Historical acceptance reports are archived and do not replace a fresh environment check.
> Navigation: [Documentation index](../docs/README.md) · [Architecture](architecture.md) · [Custom teams](custom-teams.md) · [Providers](llm-providers.md).

## Set up the local environment

Open PowerShell in the AgentLab repository. The project targets Python 3.13. Start Docker Desktop for tasks that execute Python in a container.

```powershell
conda activate agentlab
python --version
docker run --rm python:3.13-slim python -c "print('sandbox ok')"
```

Configure the provider in the repository's local `.env`. For DeepSeek, set `LLM_PROVIDER=deepseek` and fill in `LLM_BASE_URL`, `LLM_MODEL` and `LLM_API_KEY`. For HKGAI, set `LLM_PROVIDER=hkgai` and fill in `AI_REVIEW_BASE_URL`, `AI_REVIEW_MODEL` and `AI_REVIEW_API_KEY`. Put your own key in the local file and keep it out of Git. Environment variables set in the shell take precedence over the file. See [provider setup](llm-providers.md).

## Use the browser interface

```powershell
python -m pip install -r requirements.txt
python -m src.ui.gradio_app
```

Open the address printed in the terminal. The default is `http://127.0.0.1:7860`. If the port is occupied, set `$env:GRADIO_SERVER_PORT = '7862'` before starting. Keep the terminal running. To reload a new code or provider configuration, stop the server with **Ctrl+C** and run the command again.

| I want to… | What to do |
|---|---|
| Ask a question or start a task | Click **New chat**, use **Default roles**, and enter a natural-language request in the chat box. For example, “Implement a Python min-heap and include tests.” |
| Start a course scenario | Click **New chat**, open **Role Initialization**, select **Custom roles**, then use **Upload roles and start chat**. Select the scenario's `01_role_initialization.md`. A successful upload opens a new group with its member IDs displayed. |
| Use a custom roster again | Select it under **Saved settings** and click **Start chat with settings**. Each new group has its own conversation history. Custom JSON rosters declare each role's tools. A team expected to discover and verify public sources needs a role with `web_search` and `fetch_url`. |
| Run the two course tasks in sequence | Paste the request from `02_task_1.md` into the group chat. After it finishes, paste the request from `03_task_2.md` into the same chat. If Task 2 extends a prior delivery, name the system or file when multiple earlier deliveries could match. |
| Provide a data file | Use **Upload files** below the message box. Attach UTF-8 `.txt` or `.md` files. The limits are eight files, 1 MiB per file and 4 MiB per message. An execution uses a frozen copy of its input. |
| Answer a question or approve an action | Reply in chat to a question asked there. For an in-progress request, use **Pending requests**. Choose **Approve** or **Reject** for an action, or enter an answer for a clarification. Expand **Review code** when you want to see the code. The interface saves the response and attempts to resume automatically. |
| Inspect progress and retrieve files | Check the status above the chat, **Live activity** and **Subtasks and metrics**. Click a delivered filename to preview it in chat, or select it in **Workspace** to preview or download. Use **Recent chats** to reopen a conversation. |

### Open a delivered website

A self-contained HTML file, such as an offline slide deck, can be previewed or downloaded and opened directly in a browser. A Flask template uses server-generated data and is shown as source in AgentLab. For a Flask delivery, keep the file structure together and follow its own README. For example, the verified meeting-room dashboard has a separate `requirements.txt`. Install those dependencies in the delivery folder, run `python app.py`, open the address Flask prints, and visit `/dashboard`. The Flask address is separate from the AgentLab interface.

## Inspect task memory

New tasks launched from natural-language chat enable Agent memory by default. Expand **Memory Lab** to compare memory on and off in an isolated experiment or inspect memory activity by run ID. **Offline Script** needs no model API. **DeepSeek Test** uses the optional local `NLP_TEST_*` settings.

## Use the command line

From the repository root, use the unified CLI with PowerShell:

```powershell
python -m src.cli.app --help
python -m src.cli.app chat
python -m src.cli.app run --task tasks/fibonacci.json
```

In `chat`, type a natural-language request. Use `/history` to inspect the conversation, `/run tasks/fibonacci.json` to run a saved definition, and `/exit` to leave. To reopen the conversation, run `python -m src.cli.app chat --session-id SESSION_ID` with the ID printed at the start. The `run` command prints a separate task run ID.

### Create and use a course group

```powershell
$scenario = 'Mid_Test/scenario_1_software_engineering 2'
python -m src.cli.app create-scenario --roles-file "$scenario/01_role_initialization.md"
$groupId = 'PASTE_GROUP_RUN_ID'
$conversationId = 'PASTE_CONVERSATION_ID'
python -m src.cli.app conversations --run-id $groupId

$goal = Get-Content -LiteralPath "$scenario/02_task_1.md" -Raw -Encoding utf8
python -m src.cli.app send --run-id $groupId --conversation $conversationId --start-task --text "$goal"
python -m src.cli.app messages --run-id $groupId --conversation $conversationId
```

Replace the two IDs with the values printed at group creation. To use JSON settings, replace `--roles-file` with `--config <path-to-team.json>`. For the dashboard follow-up, load `03_task_2.md` into `$goal` and add `--continue-from VERIFIED_RUN_ID` to the same `send` command. Use the child run ID of the verified booking system. Use an ordinary `send --to ACTOR_ID --text "…"` to post a message without starting a task.

If the CLI asks a planning question before returning a child run ID, submit the original goal with your answer as a new `send --start-task` request. The `answer` command below applies to a pending request on an existing child run.

### Inspect or continue a task

```powershell
$runId = 'PASTE_TASK_RUN_ID'
python -m src.cli.app status --run-id $runId
python -m src.cli.app metrics --run-id $runId
python -m src.cli.app requests --run-id $runId
```

With the pending request ID, use the one command that matches your decision:

```powershell
$requestId = 'PASTE_REQUEST_ID'
python -m src.cli.app answer --run-id $runId --request-id $requestId --text "Use SQLite."
python -m src.cli.app approve --run-id $runId --request-id $requestId
python -m src.cli.app reject --run-id $runId --request-id $requestId --reason "Do not push this commit."
```

The CLI saves the decision. Run `python -m src.cli.app resume --run-id $runId` to continue from a safe checkpoint. The terminal prints the output directory. To see previously handled requests, add `--status ALL` to `requests`.

## Common problems

| Symptom | What to check |
|---|---|
| Browser connection refused | Start Gradio and open the exact address and port shown in its terminal. |
| `gradio` has no attribute `Blocks` | Activate the intended Conda environment and install the repository requirements using that environment's `python -m pip`. |
| Research cannot start | Check that the selected role settings grant web tools. For the course news task, import the Newsroom role file. |
| DeepSeek HTTP 402 | Check the balance for the account associated with the active key. After resolving it, submit a new task if the earlier run is terminal. |
| A command asks for an ID | Use the group ID and conversation ID for messages, the child run ID for execution status and metrics, and the request ID for a specific clarification or approval. |
