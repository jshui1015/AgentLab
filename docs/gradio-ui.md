# Gradio interface

From the repository root:

```bash
python -m pip install -r requirements-ui.txt
python -m src.ui.gradio_app
```

Open the local address printed at startup. The default is `http://127.0.0.1:7860`. Set `GRADIO_SERVER_PORT` to use another port. The service binds to localhost. Configure HKGAI and Docker using the [README](../README.md).

## Chat, tasks, and workspace

- Start a new chat or select an earlier chat in the scrollable **Recent chats** list. Deleting a chat removes its conversation history. Its task runs and deliverables are retained.
- Write a task in plain language. The status above the conversation and the **Live activity** panel show runtime progress.
- Use **Pending requests** to answer a clarification or approve or reject an action. Rejection reasons are optional. A submitted decision resumes execution when the checkpoint permits it.
- Open an accepted file from the response or from **Workspace**. The workspace distinguishes inputs, drafts, approval snapshots, and verified files. Preview is limited to files associated with the current run.

## Attach an input file

Select **Upload files** beneath the message box. Attach up to eight UTF-8 `.txt` or `.md` files, each at most 1 MiB and together at most 4 MiB. Remove unwanted files before sending. File names must be unique within the message.

For a sales file, try: “Summarize sales by category and save report.md.” The task uses a frozen input copy, including after resume. Open **Workspace** to inspect the input and the verified report.

## Verification

Run `python -m unittest tests.test_ui_workspace tests.test_uploads -v` for workspace and upload checks. Browser interaction and real HKGAI runs can be verified separately.
