"""Local AgentLab demo. Business logic lives in the shared application layer."""
import json
import re
from concurrent.futures import ThreadPoolExecutor
from html import escape
from pathlib import Path
from queue import Empty, Queue
from time import monotonic
from uuid import uuid4

from src.application import group_tasks, human_requests, messaging, runs, scenarios
from src.application.assistant import create_assistant, resume_assistant
from src.application.chat import delete_chat, list_recent_sessions
from src.application.workspace import pending_code, read_preview, workspace_view
from src.orchestration.activity import observe_activity


_TASK_STATES = {
    "SUCCEEDED": ("Completed", "success"),
    "FAILED": ("Failed", "error"),
    "RUNNING": ("Running", "running"),
    "WAITING_HUMAN": ("Awaiting reply", "waiting"),
    "WAITING_APPROVAL": ("Awaiting approval", "waiting"),
    "UNKNOWN": ("Needs review", "waiting"),
    "CANCELLED": ("Cancelled", "neutral"),
}

_TASK_PANEL_CSS = """
.agentlab-chat-loading {
    display: flex;
    align-items: center;
    gap: 0.65rem;
    padding: 0.5rem 0.75rem;
    color: var(--body-text-color);
}
.agentlab-chat-loading::before {
    content: "";
    width: 0.9rem;
    height: 0.9rem;
    border: 2px solid currentColor;
    border-right-color: transparent;
    border-radius: 50%;
    animation: agentlab-chat-spin 0.8s linear infinite;
}
@keyframes agentlab-chat-spin { to { transform: rotate(1turn); } }
@media (prefers-reduced-motion: reduce) {
    .agentlab-chat-loading::before { animation: none; }
}


#recent-conversations {
    max-height: min(68dvh, 680px);
    overflow-y: auto;
    overscroll-behavior-y: contain;
}
#recent-conversations { border: 0; scrollbar-width: thin; }
#recent-conversations [role="radiogroup"], #recent-conversations .wrap {
    display: flex;
    flex-direction: column;
    align-items: stretch;
    gap: 3px;
}
#recent-conversations label:has(input[type="radio"]) {
    display: flex;
    box-sizing: border-box;
    width: 100%;
    min-width: 0;
    margin: 0;
    padding: 7px 9px;
    border: 1px solid transparent;
    border-radius: 7px;
    background: transparent;
    cursor: pointer;
}
#recent-conversations label:has(input[type="radio"]):hover,
#recent-conversations label:has(input:checked) {
    background: var(--background-fill-secondary);
}
#recent-conversations label:has(input:checked) {
    border-color: var(--border-color-primary);
    font-weight: 600;
}
#recent-conversations label:has(input:focus-visible) {
    outline: 2px solid var(--color-accent);
    outline-offset: -2px;
}
#recent-conversations input[type="radio"] {
    position: absolute;
    width: 1px;
    height: 1px;
    opacity: 0;
}
#recent-conversations label:has(input[type="radio"]) > :not(input) {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}
#delete-recent {
    align-self: flex-end;
    flex: 0 0 auto;
    width: max-content;
    min-width: max-content;
    background: transparent;
    border-color: transparent;
    color: var(--body-text-color-subdued);
    font-size: 12px;
}
#delete-recent:hover {
    background: var(--background-fill-secondary);
    color: var(--body-text-color);
}
#chat-task-toolbar, #task-actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
    background: transparent !important;
}
#chat-task-toolbar {
    justify-content: space-between;
    flex-wrap: nowrap;
}
#chat-task-toolbar > * { min-width: 0; }
#task-actions {
    flex: 0 0 auto;
    justify-content: flex-end;
    margin-inline-start: auto;
    width: auto;
    min-width: max-content;
}
#task-refresh, #task-resume, #task-actions button {
    flex: 0 0 auto;
    width: max-content;
    min-width: max-content !important;
    white-space: nowrap;
    min-height: 32px;
    padding: 4px 12px;
    border-radius: 7px;
    font-size: 13px;
    font-weight: 500;
}
#task-summary { background: transparent; }
.task-state {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 4px 10px;
    border-radius: 999px;
    font-size: 13px;
    font-weight: 600;
    white-space: nowrap;
    color: var(--body-text-color);
    background: var(--background-fill-secondary);
}
.task-state::before {
    content: "";
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: currentColor;
}
.task-state--success { color: #166534; background: #dcfce7; }
.task-state--running { color: #1e40af; background: #dbeafe; }
.task-state--waiting { color: #854d0e; background: #fef3c7; }
.task-state--error { color: #991b1b; background: #fee2e2; }
#task-receipt {
    padding: 8px 10px;
    border-radius: 7px;
    background: var(--background-fill-secondary);
    color: var(--body-text-color);
    overflow-wrap: anywhere;
    font-size: 13px;
}
#task-activity {
    box-sizing: border-box;
    padding: 10px 12px;
    border: 1px solid var(--border-color-primary);
    border-radius: 10px;
    background: var(--background-fill-secondary);
}
#task-activity .activity-heading {
    margin-bottom: 4px;
    font-size: 13px;
    font-weight: 600;
    color: var(--body-text-color);
}
#task-activity .activity-idle, #task-activity pre {
    margin: 0;
    font-size: 12px;
    line-height: 1.6;
    color: var(--body-text-color-subdued);
}
#task-activity pre {
    max-height: 160px;
    overflow: auto;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    background: transparent;
    padding: 0;
}
#task-activity:has(.activity-running) { order: -1; }
#task-chat details > summary { cursor: pointer; }
#task-chat details pre { max-height: 320px; overflow: auto; }
"""


_WORKSPACE_LINK_JS = """
() => {
    document.addEventListener("click", (event) => {
        const link = event.target.closest?.("#task-chat a[href^='#artifact-']");
        if (!link) return;
        const input = document.querySelector("#workspace-link textarea");
        if (!input) return;
        event.preventDefault();
        const target = link.getAttribute("href").slice("#artifact-".length);
        input.value = JSON.stringify([target, Date.now()]);
        input.dispatchEvent(new Event("input", {bubbles: true}));
        document.getElementById("task-workspace")?.scrollIntoView({block: "nearest"});
    });
}
"""


def _activity_panel(lines=(), *, running=False):
    heading = '<div class="activity-heading">Live activity</div>'
    if not lines:
        return heading + '<p class="activity-idle">Waiting for a task</p>'
    content = escape("\n".join(reversed(lines[-100:])))
    opened = " open" if running else ""
    style = ' class="activity-running"' if running else ""
    return (f'<details{style}{opened}><summary class="activity-heading">Live activity</summary>'
            f'<pre aria-label="Activity log" tabindex="0">{content}</pre></details>')


def _status_badge(status, can_resume):
    label, tone = _TASK_STATES.get(status, (status, "neutral"))
    if can_resume and status in {"WAITING_APPROVAL", "WAITING_HUMAN"}:
        label = "Ready to resume"
    return (f'<span class="task-state task-state--{tone}" role="status" '
            f'title="{escape(status)}">{escape(label)}</span>')


def _present_run(history, run_id, message):
    """Replace the persisted technical summary in the displayed chat."""
    messages = list(history)
    for index in range(len(messages) - 1, -1, -1):
        entry = messages[index]
        if (entry["role"] == "assistant" and entry["content"].startswith(("Task status: ", "任务状态："))
                and any(line in entry["content"].splitlines() for line in (f"Run ID: {run_id}", f"运行 ID：{run_id}"))):
            messages[index] = {**entry, "content": message}
            return messages
    return [*messages, {"role": "assistant", "content": message}]


def delivered_files(run_id):
    if runs.get_run_status(run_id)["status"] != "SUCCEEDED":
        return {}
    workspace = runs.get_run_workspace(run_id)
    task = runs.read_run_checkpoint(run_id)["metadata"]["task"]
    files = {}
    for name in task["output_files"]:
        relative = Path(name)
        path = workspace / relative
        if (relative.is_absolute() or relative.drive or ".." in relative.parts
                or relative.suffix.lower() not in {".py", ".md", ".txt"}
                or path != path.resolve() or not path.is_file()):
            continue
        files[name] = path
    return files


def preview_file(run_id, filename):
    if not filename:
        return ""
    path = delivered_files(run_id).get(filename)
    if path is None:
        raise ValueError("This file is not a deliverable of this run.")
    return read_preview(path).decode("utf-8-sig")


def _uses_chinese(text):
    if re.search(r"(?:用|以|使用)中文(?:回答|回复)|(?:answer|reply|respond)\s+in Chinese\b", text, re.IGNORECASE):
        return True
    return bool(re.search(r"[\u3400-\u9fff]", text)) and not re.search(
        r"请用英文|用英语|in English\b", text, re.IGNORECASE
    )


def _elapsed_label(seconds, *, chinese, task=False):
    if seconds is None:
        return ""
    label = ("任务总耗时" if task else "回复耗时") if chinese else (
        "Total task time" if task else "Response time"
    )
    value = f"{seconds:.2f} {'秒' if chinese else 's'}"
    return f"\n\n**{label}** · {value}"


def _inline_file_preview(name, path, chinese=False):
    limit = 16 * 1024
    try:
        with path.open("rb") as stream:
            data = stream.read(limit + 1)
        source = data[:limit].decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
        # Prevent Markdown from parsing blank lines or embedded HTML in the source.
        encoded = escape(source).replace("\n", "&#10;")
        content = f"<pre><code>{encoded}</code></pre>"
        if len(data) > limit:
            content += ("<p>预览已截断，可在工作区查看完整文件。</p>" if chinese
                        else "<p>Preview truncated. Open the workspace for the full file.</p>")
    except OSError:
        content = "<p>无法预览此文件。</p>" if chinese else "<p>This file could not be previewed.</p>"
    return f"<details><summary><code>{escape(name)}</code></summary>{content}</details>"


def _group_history(group):
    records = messaging.list_visible_messages(group["id"], messaging.CLI_HUMAN, group["conversation_id"])
    history, active_run = [], ""
    newest_receipts = {}
    for message in records:
        if message["kind"] == "task_receipt":
            newest_receipts[message["task_id"]] = message["id"]
    for message in records:
        text = message["content"]
        run_id = message["task_id"]
        if message["kind"] == "task_receipt":
            if newest_receipts[run_id] != message["id"]:
                continue
            status, _, detail = text.partition(" · ")
            if status in group_tasks._REPORTABLE:
                active_run = run_id
                text = f"Task status: {status}\nRun ID: {run_id}\n{detail}"
            else:
                text = detail or text
        history.append({"role": "user" if message["sender_id"] == messaging.CLI_HUMAN else "assistant",
                        "content": text})
    return history, active_run


def build_app():
    import gradio as gr

    def send(text, session_id, run_id, attachments, group, role_mode, started):
        if not (text or "").strip():
            raise gr.Error("Enter a message.")
        from src.application.uploads import authorize_uploads

        if group:
            with authorize_uploads(runs.PROJECT_ROOT, attachments or []) as grants:
                result = group_tasks.launch_auto(
                    group["id"], messaging.CLI_HUMAN, group["conversation_id"], text, uuid4().hex,
                    on_started=started, attachments=grants,
                )
            messages, latest_run = _group_history(group)
            return messages, "", result.get("run_id") or latest_run, "", recent_choices("team:" + group["id"])
        if role_mode == "Custom roles":
            raise ValueError("Choose saved settings or import a role file before sending.")
        session_id = (session_id or "").strip()
        session = resume_assistant(session_id) if session_id else create_assistant()
        latest = []
        def task_started(new_id):
            latest.append(new_id)
            started(new_id)
        session.on_task_started = task_started
        with authorize_uploads(runs.PROJECT_ROOT, attachments or []) as grants:
            session.reply(text, attachments=grants)
        return (session.history(), session.session_id, latest[-1] if latest else run_id, "",
                recent_choices(session.session_id))

    def recent_choices(selected=None):
        entries = list_recent_sessions(limit=None, include_timestamp=True)
        for group in scenarios.list_groups():
            title = group["title"] or group["name"] + " · " + group["id"][:6]
            label = title[:42] + ("…" if len(title) > 42 else "")
            entries.append((label, "team:" + group["id"], group["updated_at"]))
        choices = [(title, identity) for title, identity, _ in sorted(entries, key=lambda row: row[2], reverse=True)]
        return gr.Radio(choices=choices, value=selected if selected in dict(choices).values() else None)

    def role_choices():
        groups = scenarios.list_groups()
        settings = {}
        for group in groups:
            settings.setdefault(group["settings_key"], group)
        labels = [
            (f'{item["name"]} · {", ".join(m for m in item["members"] if m != messaging.CLI_HUMAN)} '
             f'({key[:6]})', item["id"])
            for key, item in settings.items()
        ]
        return gr.Dropdown(choices=labels, value=None)

    def start_saved_group(source_group_id):
        if not source_group_id:
            raise ValueError("Select saved role settings first.")
        group_id, _ = scenarios.start_from_settings(source_group_id)
        return (*open_group(group_id), role_choices(), recent_choices("team:" + group_id), gr.Button(interactive=False))

    def open_group(group_id):
        group = next((item for item in scenarios.list_groups() if item["id"] == group_id), None)
        if not group:
            if group_id:
                raise ValueError("Scenario team could not be opened.")
            return [], "", "", "", None, gr.HTML(value="", visible=False), gr.Radio(value="Default roles", interactive=True)
        messages, run_id = _group_history(group)
        members = ", ".join(member for member in group["members"] if member != messaging.CLI_HUMAN)
        header = gr.HTML(value=f"<strong>{escape(group['name'])}</strong><br>{escape(members)}", visible=True)
        return messages, "", run_id, "", group, header, gr.Radio(value="Custom roles", interactive=False)

    def import_group(upload):
        if not upload:
            raise ValueError("Choose a role Markdown or team JSON file.")
        suffix = Path(upload).suffix.lower()
        if suffix not in {".md", ".json"}:
            raise ValueError("Only role Markdown and team JSON are supported.")
        group_id, _ = scenarios.create_group(**({"roles_file": upload} if suffix == ".md" else {"config": upload}))
        return (*open_group(group_id), role_choices(), recent_choices("team:" + group_id),
                gr.Button(interactive=False), gr.File(value=None))

    def open_recent(selected):
        if not selected:
            return [gr.skip()] * 8
        if selected.startswith("team:"):
            return (*open_group(selected.removeprefix("team:")), gr.Button(interactive=False))
        messages, latest = load_chat(selected)
        return messages, selected, latest, "", None, gr.HTML(value="", visible=False), gr.Radio(
            value="Default roles", interactive=True), gr.Button(interactive=True)

    def load_chat(session_id):
        session = resume_assistant((session_id or "").strip())
        history = session.history()
        latest = session.latest_run_id()
        if latest is None:
            for message in reversed(history):
                if message["role"] != "assistant":
                    continue
                match = re.search(r"(?m)^(?:Run ID: |运行 ID：)([0-9a-f]{32})\s*$", message["content"])
                if match:
                    latest = match[1]
                    break
        return history, latest or ""

    def decision_fields(operation):
        return (
            gr.Textbox(value="", visible=operation == "Answer"),
            gr.Accordion(visible=operation == "Reject", open=False),
            "",
            gr.Button(value={"Approve": "Approve and continue", "Reject": "Reject and continue",
                             "Answer": "Submit answer and continue"}.get(operation, "Confirm and continue"),
                      interactive=bool(operation)),
        )

    def request_fields(run_id, records, selected=None, *, code_preview=None):
        selected = selected or (records[0]["id"] if records else None)
        request = next((r for r in records if r["id"] == selected), None)
        choices, entry, code = pending_code(run_id, request) if code_preview is None else code_preview
        operations = ["Answer"] if request and request["kind"] == "clarification" else ["Approve", "Reject"] if request else []
        labels = [(f"{r['requesting_agent_id']} · {r.get('action_name') or 'Clarification'} · {r['question'].partition(chr(10))[0]}", r["id"])
                  for r in records]
        operation = "Answer" if operations == ["Answer"] else None
        return (request or {}, gr.Dropdown(choices=labels, value=selected),
                gr.Textbox(value=request["question"] if request else "", visible=bool(request)),
                gr.Radio(choices=operations, value=operation, visible=bool(operations) and operation != "Answer"),
                gr.Dropdown(choices=choices, value=entry, visible=bool(choices)),
                gr.Code(value=code, visible=bool(code)), gr.Group(visible=bool(records)),
                *decision_fields(operation))

    def select_request(run_id, selected):
        run_id = (run_id or "").strip()
        records = human_requests.list_requests(run_id) if run_id else []
        return request_fields(run_id, records, selected)

    def select_code(run_id, selected, filename):
        if not filename or not selected or not run_id:
            return ""
        records = human_requests.list_requests(run_id.strip())
        request = next((r for r in records if r["id"] == selected), None)
        return pending_code(run_id.strip(), request, filename)[2]

    def update_workspace(run_id, selected=None, *, open_panel=False):
        run_id = (run_id or "").strip()
        choices, current, content, note = workspace_view(run_id, selected)
        suffix = Path(json.loads(current)[-1]).suffix.lower() if current else ""
        language = {".py": "python", ".md": "markdown"}.get(suffix)
        panel = gr.Accordion(visible=bool(run_id), open=True) if open_panel else gr.Accordion(visible=bool(run_id))
        return (panel,
                gr.Dropdown(choices=choices, value=current, visible=bool(choices)),
                gr.Code(value=content, language=language, visible=bool(current) and not note),
                gr.Markdown(value=note, visible=bool(note)))

    def open_artifact(run_id, payload):
        from urllib.parse import unquote

        try:
            target, _ = json.loads(payload)
            target_run, name = json.loads(unquote(target))
        except (TypeError, ValueError):
            return [gr.skip()] * 4
        if target_run != run_id or not isinstance(name, str):
            return [gr.skip()] * 4
        key = json.dumps([run_id, "Verified", "", "", name], ensure_ascii=False)
        return update_workspace(run_id, key, open_panel=True)

    def refresh(run_id, history, receipt=""):
        run_id = (run_id or "").strip()
        title = next((m["content"] for m in history
                      if m["role"] == "user" and isinstance(m["content"], str) and m["content"].strip()), "")
        title = " ".join(title.split())
        heading = gr.Accordion(label=(title[:48] + ("…" if len(title) > 48 else "")) or "New chat")
        receipt_update = gr.HTML(value=escape(receipt), visible=bool(receipt))
        if not run_id:
            return (history, gr.HTML(value="", visible=False), [], "", {}, gr.Markdown(visible=True), gr.Column(visible=False),
                    gr.Button(visible=False), receipt_update, gr.Row(visible=False), heading, *request_fields("", []))
        snapshot = runs.get_run_status(run_id)
        nodes = [[node["id"], node.get("assigned_agent_id"), node["status"],
                  node.get("attempt_count", 0)] for node in snapshot["subtasks"]]
        files = delivered_files(run_id)
        records = human_requests.list_requests(run_id)
        code_preview = pending_code(run_id, records[0] if records else None)
        fields = request_fields(run_id, records, code_preview=code_preview)
        status_text = snapshot["status"]
        request = next((m["content"] for m in reversed(history) if m["role"] == "user"), "")
        chinese = _uses_chinese(request)
        labels = {"SUCCEEDED": "已完成", "FAILED": "执行失败", "RUNNING": "执行中",
                  "WAITING_HUMAN": "等待回复", "WAITING_APPROVAL": "等待审批",
                  "UNKNOWN": "需要核查", "CANCELLED": "已取消"}
        label = labels.get(status_text, status_text) if chinese else _TASK_STATES.get(status_text, (status_text, "neutral"))[0]
        message = f"**{label}**"
        if files:
            message = "**Implementation and independent verification are complete.**\n\nSelect a filename to preview it here. Use the workspace to download files.\n\n"
            if chinese:
                message = "**实现和独立验收已完成。**\n\n点击文件名展开预览，也可以在右侧工作区下载。\n\n"
            message += "\n\n".join(_inline_file_preview(name, path, chinese) for name, path in files.items())
        elif records:
            guidance = "请在右侧处理请求，提交后继续执行。" if chinese else "Respond in the side panel to continue."
            message += "\n\n" + records[0]["question"] + "\n\n" + guidance
        elif status_text in {"WAITING_HUMAN", "WAITING_APPROVAL"}:
            message += ("\n\n决定已保存，可以在右侧恢复执行。" if chinese
                        else "\n\nDecision saved. Resume from the side panel.")
        metrics = runs.get_run_metrics(run_id)
        message += _elapsed_label(metrics["total_elapsed_seconds"], chinese=chinese, task=True)
        if snapshot.get("error"):
            message += "\n\n" + snapshot["error"]
        can_resume = (snapshot["can_resume"] and not records
                      and snapshot["status"] not in {"SUCCEEDED", "FAILED", "CANCELLED"})
        return (_present_run(history, run_id, message),
                gr.HTML(value=_status_badge(status_text, can_resume), visible=True),
                nodes, snapshot["workspace"], metrics,
                gr.Markdown(visible=False), gr.Column(visible=True),
                gr.Button(visible=can_resume), receipt_update, gr.Row(visible=True), heading, *fields)

    def decide(run_id, request_id, decision, text, reason, session_id, history):
        if not request_id:
            raise ValueError("Select a request first.")
        run_id = run_id.strip()
        session_id = (session_id or "").strip()
        history = resume_assistant(session_id).history() if session_id else history
        if decision == "Answer":
            record = human_requests.answer_request(run_id, request_id, text)
        elif decision in {"Approve", "Reject"}:
            record = human_requests.decide_approval(
                run_id, request_id, "approve" if decision == "Approve" else "reject",
                (reason or "").strip() or None if decision == "Reject" else None)
        else:
            raise ValueError("Select a valid action.")
        receipt = f"{record['status']}. Execution resumed."
        try:
            runs.resume_run(run_id)
        except (OSError, ValueError) as exc:
            receipt = f"{record['status']}. Decision saved, but resume failed: {exc}"
        return refresh(run_id, history, receipt)

    def resume(run_id, history):
        runs.resume_run(run_id.strip())
        return refresh(run_id, history)

    def handle_errors(callback):
        def invoke(*args):
            try:
                return callback(*args)
            except (OSError, ValueError) as exc:
                raise gr.Error(str(exc)) from exc
        return invoke

    def stream_activity(callback, output_count, *, show_chat=False):
        def stream(*args):
            if show_chat:
                text, session_id, run_id, attachments, group, role_mode, history = args
                if not (text or "").strip():
                    raise gr.Error("Enter a message.")
                pending = [*(history or []), {"role": "user", "content": text.strip()}]
                args = (text, session_id, run_id, attachments, group, role_mode)
            started_at = monotonic()
            loading_text = ("正在生成回复…" if show_chat and _uses_chinese(text)
                            else "Generating a response…" if show_chat else "Continuing the task…")
            loading = gr.HTML(value=f'<div class="agentlab-chat-loading" role="status">{loading_text}</div>',
                              visible=True)
            idle = gr.HTML(value="", visible=False)
            updates = Queue()
            lines = ["Started"]
            active_run = None if show_chat else args[0]

            def execute():
                with observe_activity(updates.put):
                    if show_chat:
                        return callback(*args, lambda new_id: updates.put((new_id,)))
                    return callback(*args)

            with ThreadPoolExecutor(max_workers=1) as worker:
                result = worker.submit(execute)
                unchanged = [gr.skip()] * output_count
                initial = (*unchanged[:3], "", unchanged[4], pending) if show_chat else unchanged
                yield (*initial, _activity_panel(lines, running=True), gr.Timer(active=bool(active_run)), loading)
                while not result.done() or not updates.empty():
                    try:
                        event = updates.get(timeout=0.25)
                    except Empty:
                        continue
                    if isinstance(event, tuple):
                        active_run = event[0]
                        bound = [*unchanged]
                        bound[2] = active_run
                        yield (*bound, _activity_panel(lines, running=True), gr.Timer(active=True), gr.skip())
                    else:
                        lines.append(event)
                        frame = list(unchanged)
                        if show_chat and active_run:
                            progress = "\n".join(f"- {line}" for line in lines[-4:])
                            heading = "**正在处理任务**" if _uses_chinese(text) else "**Working on the task**"
                            frame[-1] = [*pending, {"role": "assistant", "content": heading + "\n\n" + progress}]
                        yield (*frame, _activity_panel(lines, running=True), gr.skip(), gr.skip())
                try:
                    outputs = result.result()
                except (OSError, ValueError) as exc:
                    failed = (*unchanged[:3], text, unchanged[4], [
                        *pending, {"role": "assistant", "content": ("处理失败：" if _uses_chinese(text) else "Request failed: ") + str(exc)}]
                    ) if show_chat else unchanged
                    yield (*failed, _activity_panel([*lines[-99:], f"Request failed · {exc}"]), gr.Timer(active=False), idle)
                    return
                if show_chat:
                    if not active_run:
                        messages, *rest = outputs
                        last = messages[-1]
                        duration = _elapsed_label(monotonic() - started_at, chinese=_uses_chinese(text))
                        messages = [*messages[:-1], {**last, "content": last["content"] + duration}]
                        outputs = (messages, *rest)
                    outputs = (*outputs, gr.skip() if active_run else outputs[0])
                yield (*outputs, _activity_panel([*lines[-99:], "Processing finished"]), gr.Timer(active=False), idle)
        return stream

    with gr.Blocks(title="AgentLab", analytics_enabled=False) as demo:
        gr.Markdown("# AgentLab")
        with gr.Row():
            with gr.Column(scale=1, min_width=165):
                new_chat = gr.Button("New chat")
                with gr.Accordion("Role Initialization", open=False) as role_panel:
                    role_mode = gr.Radio(["Default roles", "Custom roles"], value="Default roles", label="Roles for this chat")
                    with gr.Group(visible=False) as custom_settings:
                        teams = gr.Dropdown(label="Saved settings", choices=[], interactive=True)
                        start_team = gr.Button("Start chat with settings")
                        role_upload = gr.File(label="Role file (.md or .json)", file_types=[".md", ".json"], type="filepath")
                        import_team = gr.Button("Import roles and start chat")
                group_state = gr.State()
                team_header = gr.HTML(visible=False)
                recent = gr.Radio(label="Recent chats", choices=[], interactive=True, container=False, elem_id="recent-conversations")
                delete_button = gr.Button("Delete selected chat", size="sm", elem_id="delete-recent")
            with gr.Column(scale=3):
                with gr.Accordion("New chat", open=False) as conversation_heading:
                    with gr.Row():
                        session_id = gr.Textbox(label="Chat session ID")
                        load = gr.Button("Load chat", scale=0)
                with gr.Row(elem_id="chat-task-toolbar", visible=False) as chat_task_toolbar:
                    status = gr.HTML(container=False, min_width=0, visible=False)
                    refresh_button = gr.Button("Refresh", size="sm", variant="secondary", scale=0, elem_id="task-refresh")
                chat = gr.Chatbot(label="Chat", height="clamp(380px, 68dvh, 820px)",
                                  sanitize_html=True, elem_id="task-chat")
                chat_loading = gr.HTML(value="", visible=False, container=False)
                workspace_link = gr.Textbox(visible="hidden", elem_id="workspace-link", show_label=False, lines=2)
                history = gr.State([])
                prompt = gr.Textbox(label="Message", placeholder="Example: Summarize sales by category and save report.md")
                attachments = gr.File(label="Attachments", file_count="multiple",
                                      file_types=[".txt", ".md"], type="filepath", interactive=True, visible=False)
                with gr.Row():
                    upload_button = gr.UploadButton("Upload files", file_count="multiple", file_types=[".txt", ".md"], scale=1)
                    send_button = gr.Button("Send", variant="primary", scale=1)
                def append_uploads(selected, current):
                    values = [*(current or []), *(selected or [])]
                    if len(values) > 8:
                        raise gr.Error("Attach up to 8 files per message.")
                    return gr.update(value=values or None, visible=bool(values))
                upload_button.upload(append_uploads, [upload_button, attachments], attachments, api_visibility="private")
                attachments.change(lambda files: gr.update(visible=bool(files)), attachments, attachments,
                                  api_visibility="private")
            with gr.Column(scale=2):
                gr.Markdown("### Current task")
                empty = gr.Markdown("Start a task in chat to see its progress and results.")
                run_id = gr.State("")
                with gr.Column(visible=False, elem_id="task-summary") as active:
                    with gr.Row(elem_id="task-actions"):
                        resume_button = gr.Button("Resume", size="sm", variant="primary", scale=0,
                                                  visible=False, elem_id="task-resume")
                    with gr.Group(visible=False) as pending_panel:
                        gr.Markdown("#### Pending requests")
                        request_id = gr.Dropdown(label="Select a request", interactive=True)
                        request_question = gr.Textbox(label="Request and review findings", interactive=False,
                                                      lines=3, max_lines=12, visible=False)
                        pending_file = gr.Dropdown(label="Code to run", interactive=True)
                        pending_preview = gr.Code(label="Approval snapshot", language="python", interactive=False)
                        decision = gr.Radio([], label="Action", interactive=True)
                        response = gr.Textbox(label="Your answer", visible=False)
                        with gr.Accordion("Add a reason (optional)", open=False, visible=False) as reason_panel:
                            reason = gr.Textbox(label="Reason for rejection")
                        save = gr.Button("Confirm and continue", variant="primary", interactive=False)
                        with gr.Accordion("Request details", open=False):
                            requests = gr.JSON()
                    receipt = gr.HTML(visible=False, container=False, elem_id="task-receipt")
                    with gr.Accordion("Subtasks and metrics", open=False):
                        nodes = gr.Dataframe(headers=["Node", "Agent", "Status", "Attempts"], interactive=False)
                        metrics = gr.JSON()
                        workspace = gr.Textbox(label="Output directory", interactive=False)
                with gr.Accordion("Workspace", open=True, visible=False, elem_id="task-workspace") as workspace_panel:
                    workspace_note = gr.Markdown()
                    artifact = gr.Dropdown(label="File", interactive=True, visible=False)
                    preview = gr.Code(label="File preview", lines=16, max_lines=24, interactive=False,
                                      visible=False, buttons=["copy", "download"])
                activity_log = gr.HTML(value=_activity_panel(), container=False, elem_id="task-activity")
                workspace_timer = gr.Timer(value=1.5, active=False)

        chat_inputs = [prompt, session_id, run_id, attachments, group_state, role_mode]
        chat_outputs = [history, session_id, run_id, prompt, recent]
        decision_outputs = [response, reason_panel, reason, save]
        request_outputs = [requests, request_id, request_question, decision, pending_file, pending_preview, pending_panel,
                           *decision_outputs]
        run_outputs = [chat, status, nodes, workspace, metrics, empty, active, resume_button, receipt,
                       chat_task_toolbar, conversation_heading, *request_outputs]
        file_inputs = [run_id, artifact]
        file_outputs = [workspace_panel, artifact, preview, workspace_note]
        workspace_link.input(handle_errors(open_artifact), [run_id, workspace_link], file_outputs,
                             queue=False, api_visibility="private")
        for event in (send_button.click, prompt.submit):
            event(stream_activity(send, len(chat_outputs) + 1, show_chat=True), [*chat_inputs, history],
                  [*chat_outputs, chat, activity_log, workspace_timer, chat_loading], show_progress="hidden", api_visibility="private").success(
                lambda: gr.File(value=None, visible=False), outputs=attachments, api_visibility="private").success(
                handle_errors(refresh), [run_id, history], run_outputs, api_visibility="private").then(
                handle_errors(update_workspace), file_inputs, file_outputs, preprocess=False, api_visibility="private")
        group_outputs = [history, session_id, run_id, prompt, group_state, team_header, role_mode]
        import_team.click(handle_errors(import_group), role_upload,
                          [*group_outputs, teams, recent, delete_button, role_upload], api_visibility="private").success(
            handle_errors(refresh), [run_id, history], run_outputs, api_visibility="private")
        start_team.click(handle_errors(start_saved_group), teams, [*group_outputs, teams, recent, delete_button],
                         api_visibility="private").success(
            handle_errors(refresh), [run_id, history], run_outputs, api_visibility="private")
        role_mode.change(lambda mode: gr.Group(visible=mode == "Custom roles"), role_mode, custom_settings,
                         api_visibility="private")
        demo.load(handle_errors(role_choices), outputs=teams, api_visibility="private")

        def clear_group():
            return None, gr.HTML(value="", visible=False), gr.Radio(value="Default roles", interactive=True), None, gr.Button(interactive=True)

        demo.load(handle_errors(recent_choices), outputs=recent, api_visibility="private")
        def remove_recent(selected):
            if not selected:
                return [gr.skip()] * (len(chat_outputs) + 1)
            if selected.startswith("team:"):
                raise ValueError("Team chats cannot be deleted from this list.")
            delete_chat(selected)
            return [], "", "", "", recent_choices(), gr.File(value=None, visible=False)

        delete_button.click(
            handle_errors(remove_recent), recent, [*chat_outputs, attachments], preprocess=False,
            js="""(selected) => {
                if (!selected) return [null];
                const label = document.querySelector("#recent-conversations input:checked")
                    ?.closest("label")?.textContent?.trim();
                if (!window.confirm(label ? "Delete chat “" + label + "”?" : "Delete the selected chat?")) return [null];
                return [selected];
            }""",
            api_visibility="private",
        ).success(handle_errors(refresh), [run_id, history], run_outputs, api_visibility="private")
        recent.input(handle_errors(open_recent), recent, [*group_outputs, delete_button], api_visibility="private").success(
            handle_errors(refresh), [run_id, history], run_outputs, api_visibility="private")
        new_chat.click(lambda: ([], "", "", "", recent_choices(), gr.Accordion(open=True),
                                gr.File(value=None, visible=False)),
                       outputs=[*chat_outputs, role_panel, attachments], api_visibility="private").success(
            clear_group, outputs=[group_state, team_header, role_mode, teams, delete_button], api_visibility="private").success(
            handle_errors(refresh), [run_id, history], run_outputs, api_visibility="private")
        load.click(handle_errors(load_chat), session_id, [history, run_id], api_visibility="private").success(
            clear_group, outputs=[group_state, team_header, role_mode, teams, delete_button], api_visibility="private").success(
            handle_errors(refresh), [run_id, history], run_outputs, api_visibility="private")
        run_id.change(handle_errors(update_workspace), file_inputs, file_outputs, preprocess=False, queue=False, api_visibility="private")
        artifact.input(handle_errors(update_workspace), file_inputs, file_outputs, preprocess=False, queue=False, api_visibility="private")
        workspace_timer.tick(handle_errors(update_workspace), file_inputs, file_outputs, preprocess=False, queue=False,
                             show_progress="hidden", api_visibility="private")
        request_id.input(handle_errors(select_request), [run_id, request_id], request_outputs,
                         api_visibility="private")
        pending_file.input(handle_errors(select_code), [run_id, request_id, pending_file], pending_preview,
                           api_visibility="private")
        refresh_button.click(handle_errors(refresh), [run_id, history], run_outputs, api_visibility="private").then(
            handle_errors(update_workspace), file_inputs, file_outputs, preprocess=False, api_visibility="private")
        resume_button.click(stream_activity(resume, len(run_outputs)), [run_id, history],
                            [*run_outputs, activity_log, workspace_timer, chat_loading], show_progress="hidden", api_visibility="private").then(
            handle_errors(update_workspace), file_inputs, file_outputs, preprocess=False, api_visibility="private")
        decision.input(decision_fields, decision, decision_outputs, preprocess=False, api_visibility="private")
        save.click(stream_activity(decide, len(run_outputs)),
                   [run_id, request_id, decision, response, reason, session_id, history],
                   [*run_outputs, activity_log, workspace_timer, chat_loading], show_progress="hidden", api_visibility="private").then(
            handle_errors(update_workspace), file_inputs, file_outputs, preprocess=False, api_visibility="private")
    return demo


if __name__ == "__main__":
    build_app().launch(server_name="127.0.0.1", share=False, blocked_paths=[".env", "runs"],
                       css=_TASK_PANEL_CSS, js=_WORKSPACE_LINK_JS)
