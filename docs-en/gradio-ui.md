# Gradio interface

> English counterpart of [the source document](gradio-ui.md). Documentation review: 2026-11-18. This translation follows the current source document; implementation, regression results, real acceptance and merge status are separate claims.
> Navigation: [Index](../docs/README.md) · [Architecture](architecture.md) · [Custom teams](custom-teams.md) · [Providers](llm-providers.md).

From the repository root:

```bash
python -m pip install -r requirements-ui.txt
python -m src.ui.gradio_app
```

Open the local address printed at startup. The default is `http://127.0.0.1:7860`. Set `GRADIO_SERVER_PORT` to use another port. The service binds to localhost. Configure HKGAI or DeepSeek via LLM_PROVIDER, and Docker, using the [README](../README.md). See [custom teams](custom-teams.md) for roster import and team-size limits.

## Reports and conversation exports

Open **Test reports** above the chat to browse archived FinalTest reports, Mid_Test summaries, evaluation notes and completed local runs. Filter by collection or delivery status, or search by name, run ID or source file. **Refresh reports** rescans the project. **Download report** saves a static HTML copy without active links or scripts. **Execution only** means the workflow finished without a recorded delivery pass. **Missing** means no report was archived for that task. Summary documents are marked **Reference**.

On the host computer, choose an entry in **Recent chats**, then **Export conversation → Prepare export → Download conversation ZIP**. Open `conversation.html` offline or process `conversation.json`. The export includes saved messages, task receipts and linked approval and clarification records. **Include agent coordination and reviews** adds recorded assignments, task decisions, help exchanges and review feedback across linked runs. Turn it off and prepare a fresh export to omit those records.

Exports are snapshots. Review the text before sharing. Common credentials are masked, but messages can contain personal or business information. Direct messages, unrelated private messages, system prompts, raw tool payloads and attachment files are excluded. AgentLab flags unavailable linked records. An archived report alone cannot restore missing messages. Browsing and exporting do not call the model.

## Chat, tasks, and workspace

- Start a new chat or select an earlier chat in the scrollable **Recent chats** list. Deleting a chat removes its conversation history. Its task runs and deliverables are retained.
- Write a task in plain language. The status above the conversation and the **Live activity** panel show runtime progress.
- Use **Pending requests** to answer a clarification or approve or reject an action. Rejection reasons are optional. A submitted decision resumes execution when the checkpoint permits it.
- Open an accepted file from the response or from **Workspace**. The workspace distinguishes inputs, drafts, approval snapshots, and verified files. Preview is limited to files associated with the current run.

## Memory Lab

Expand **Memory Lab** to run an isolated memory-on/off comparison. Choose **Offline Script** to use scripted model responses or **DeepSeek Test** to use the local test profile. Saved comparisons can be replayed using **Load Saved Comparison (No API Calls)**. Natural-language Graph tasks use memory by default. Regular questions continue to use conversation context.

## Attach an input file

Select **Upload files** beneath the message box. Attach up to eight UTF-8 `.txt` or `.md` files, each at most 1 MiB and together at most 4 MiB. Remove unwanted files before sending. File names must be unique within the message.

For a sales file, try: “Summarize sales by category and save report.md.” The task uses a frozen input copy, including after resume. Open **Workspace** to inspect the input and the verified report.

## Verification

Run `python -m unittest tests.test_ui_workspace tests.test_uploads -v` for workspace and upload checks. Browser interaction and real HKGAI runs can be verified separately.


## Role Initialization

Select **New chat**, then choose **Default roles** or **Custom roles** in
**Role Initialization**. With custom roles, choose **Saved settings** and select
**Start chat with settings**, or upload a role Markdown or team JSON file and
select **Import roles and start chat**. A new team chat starts with its own
message history and linked runs. Open earlier custom-role conversations from
**Recent chats**, alongside conversations with the default roles.

Describe a follow-up in the team chat. AgentLab identifies the intent from
your current message and matches it locally to a previously verified delivery.
If several deliveries could match, include the project or filename in the task. The task panel handles question
responses, approvals and results. Choose **New chat** or a saved personal chat
to switch back to the default team.
