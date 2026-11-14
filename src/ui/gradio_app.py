"""Local AgentLab demo. Business logic lives in the shared application layer."""
import json
import re
from concurrent.futures import ThreadPoolExecutor
from html import escape
from pathlib import Path
from queue import Empty, Queue

from src.application import human_requests, runs
from src.application.assistant import create_assistant, resume_assistant
from src.application.chat import list_recent_sessions
from src.application.workspace import pending_code, read_preview, workspace_view
from src.orchestration.activity import observe_activity


_TASK_STATES = {
    "SUCCEEDED": ("已完成", "success"),
    "FAILED": ("执行失败", "error"),
    "RUNNING": ("执行中", "running"),
    "WAITING_HUMAN": ("等待回复", "waiting"),
    "WAITING_APPROVAL": ("等待审批", "waiting"),
    "UNKNOWN": ("需要核查", "waiting"),
    "CANCELLED": ("已取消", "neutral"),
}

_TASK_PANEL_CSS = """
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
"""


def _activity_panel(lines=()):
    heading = '<div class="activity-heading">实时活动</div>'
    if not lines:
        return heading + '<p class="activity-idle">等待任务开始</p>'
    content = escape("\n".join(reversed(lines[-100:])))
    return heading + f'<pre aria-label="实时活动日志" tabindex="0">{content}</pre>'


def _status_badge(status, can_resume):
    label, tone = _TASK_STATES.get(status, (status, "neutral"))
    if can_resume and status in {"WAITING_APPROVAL", "WAITING_HUMAN"}:
        label = "可继续执行"
    return (f'<span class="task-state task-state--{tone}" role="status" '
            f'title="{escape(status)}">{escape(label)}</span>')


def _present_run(history, run_id, message):
    """Replace the persisted technical summary in the displayed chat."""
    messages = list(history)
    for index in range(len(messages) - 1, -1, -1):
        entry = messages[index]
        if (entry["role"] == "assistant" and entry["content"].startswith("任务状态：")
                and f"运行 ID：{run_id}" in entry["content"].splitlines()):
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
        raise ValueError("该文件不是当前运行已交付的可预览产物")
    return read_preview(path).decode("utf-8-sig")


def build_app():
    import gradio as gr

    def send(text, session_id, run_id, started):
        if not (text or "").strip():
            raise gr.Error("请输入消息")
        session_id = (session_id or "").strip()
        session = resume_assistant(session_id) if session_id else create_assistant()
        latest = []
        def task_started(new_id):
            latest.append(new_id)
            started(new_id)
        session.on_task_started = task_started
        session.reply(text)
        return (session.history(), session.session_id, latest[-1] if latest else run_id, "",
                recent_choices(session.session_id))

    def recent_choices(selected=None):
        choices = list_recent_sessions()
        return gr.Radio(choices=choices, value=selected if selected in dict(choices).values() else None)

    def open_recent(selected):
        if not selected:
            return gr.skip(), gr.skip(), gr.skip(), gr.skip()
        messages, latest = load_chat(selected)
        return messages, selected, latest, ""

    def load_chat(session_id):
        session = resume_assistant((session_id or "").strip())
        history = session.history()
        latest = session.latest_run_id()
        if latest is None:
            for message in reversed(history):
                if message["role"] != "assistant":
                    continue
                match = re.search(r"(?m)^运行 ID：([0-9a-f]{32})\s*$", message["content"])
                if match:
                    latest = match[1]
                    break
        return history, latest or ""

    def request_fields(run_id, records, selected=None, *, code_preview=None):
        selected = selected or (records[0]["id"] if records else None)
        request = next((r for r in records if r["id"] == selected), None)
        choices, entry, code = pending_code(run_id, request) if code_preview is None else code_preview
        operations = ["回答"] if request and request["kind"] == "clarification" else ["批准", "拒绝"] if request else []
        labels = [(f"{r['requesting_agent_id']} · {r.get('action_name') or '澄清'} · {r['question']}", r["id"])
                  for r in records]
        return (request or {}, gr.Dropdown(choices=labels, value=selected),
                gr.Radio(choices=operations, value="回答" if operations == ["回答"] else None),
                gr.Dropdown(choices=choices, value=entry, visible=bool(choices)),
                gr.Code(value=code, visible=bool(code)), gr.Group(visible=bool(records)))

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

    def update_workspace(run_id, selected=None):
        run_id = (run_id or "").strip()
        choices, current, content, note = workspace_view(run_id, selected)
        suffix = Path(json.loads(current)[-1]).suffix.lower() if current else ""
        language = {".py": "python", ".md": "markdown"}.get(suffix)
        return (gr.Accordion(visible=bool(run_id)),
                gr.Dropdown(choices=choices, value=current, visible=bool(choices)),
                gr.Code(value=content, language=language, visible=bool(current) and not note),
                gr.Markdown(value=note, visible=bool(note)))

    def refresh(run_id, history, receipt=""):
        run_id = (run_id or "").strip()
        title = next((m["content"] for m in history
                      if m["role"] == "user" and isinstance(m["content"], str) and m["content"].strip()), "")
        title = " ".join(title.split())
        heading = gr.Accordion(label=(title[:48] + ("…" if len(title) > 48 else "")) or "新对话")
        receipt_update = gr.HTML(value=escape(receipt), visible=bool(receipt))
        if not run_id:
            return (history, gr.HTML(value="", visible=False), [], "", {}, gr.Markdown(visible=True), gr.Column(visible=False),
                    gr.Button(visible=False), receipt_update, gr.Row(visible=False), heading, *request_fields("", []))
        snapshot = runs.get_run_status(run_id)
        nodes = [[node["id"], node.get("assigned_agent_id"), node["status"],
                  node.get("attempt_count", 0)] for node in snapshot["subtasks"]]
        choices = list(delivered_files(run_id))
        records = human_requests.list_requests(run_id)
        code_preview = pending_code(run_id, records[0] if records else None)
        fields = request_fields(run_id, records, code_preview=code_preview)
        status_text = snapshot["status"]
        label = _TASK_STATES.get(status_text, (status_text, "neutral"))[0]
        message = f"**{label}**"
        if choices:
            message = "**实现和独立验收已完成。**\n\n交付文件如下，可在右侧工作区预览或下载。\n"
            message += "".join(f"\n- `{name}`" for name in choices)
        elif records:
            message += "\n\n" + records[0]["question"] + "\n\n请在右侧处理，提交后会继续执行。"
        elif status_text in {"WAITING_HUMAN", "WAITING_APPROVAL"}:
            message += "\n\n决定已保存，可在右侧继续执行。"
        if snapshot.get("error"):
            message += "\n\n" + snapshot["error"]
        can_resume = (snapshot["can_resume"] and not records
                      and snapshot["status"] not in {"SUCCEEDED", "FAILED", "CANCELLED"})
        return (_present_run(history, run_id, message),
                gr.HTML(value=_status_badge(status_text, can_resume), visible=True),
                nodes, snapshot["workspace"], runs.get_run_metrics(run_id),
                gr.Markdown(visible=False), gr.Column(visible=True),
                gr.Button(visible=can_resume), receipt_update, gr.Row(visible=True), heading, *fields)

    def decide(run_id, request_id, decision, text, session_id):
        if not request_id:
            raise ValueError("没有选中的人工请求")
        run_id = run_id.strip()
        session_id = (session_id or "").strip()
        history = resume_assistant(session_id).history() if session_id else []
        if decision == "回答":
            record = human_requests.answer_request(run_id, request_id, text)
        elif decision in {"批准", "拒绝"}:
            record = human_requests.decide_approval(
                run_id, request_id, "approve" if decision == "批准" else "reject", text or None)
        else:
            raise ValueError("请选择有效的请求操作")
        receipt = f"{record['status']}，已继续执行。"
        try:
            runs.resume_run(run_id)
        except (OSError, ValueError) as exc:
            receipt = f"{record['status']}，决定已保存，继续执行失败：{exc}"
        return "", *refresh(run_id, history, receipt)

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
                text, session_id, run_id, history = args
                if not (text or "").strip():
                    raise gr.Error("请输入消息")
                pending = [*(history or []), {"role": "user", "content": text.strip()}]
                args = (text, session_id, run_id)
            updates = Queue()
            lines = ["开始处理"]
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
                yield (*initial, _activity_panel(lines), gr.Timer(active=bool(active_run)))
                while not result.done() or not updates.empty():
                    try:
                        event = updates.get(timeout=0.25)
                    except Empty:
                        continue
                    if isinstance(event, tuple):
                        active_run = event[0]
                        bound = [*unchanged]
                        bound[2] = active_run
                        yield (*bound, _activity_panel(lines), gr.Timer(active=True))
                    else:
                        lines.append(event)
                        frame = list(unchanged)
                        if show_chat and active_run:
                            progress = "\n".join(f"- {line}" for line in lines[-4:])
                            frame[-1] = [*pending, {"role": "assistant", "content": "**正在处理任务**\n\n" + progress}]
                        yield (*frame, _activity_panel(lines), gr.skip())
                try:
                    outputs = result.result()
                except (OSError, ValueError) as exc:
                    failed = (*unchanged[:3], text, unchanged[4], [
                        *pending, {"role": "assistant", "content": f"处理失败：{exc}"}]
                    ) if show_chat else unchanged
                    yield (*failed, _activity_panel([*lines[-99:], f"处理失败 · {exc}"]), gr.Timer(active=False))
                    return
                if show_chat:
                    outputs = (*outputs, gr.skip() if active_run else outputs[0])
                yield (*outputs, _activity_panel([*lines[-99:], "本次处理结束"]), gr.Timer(active=False))
        return stream

    with gr.Blocks(title="AgentLab", analytics_enabled=False) as demo:
        gr.Markdown("# AgentLab")
        with gr.Row():
            with gr.Column(scale=1, min_width=165):
                new_chat = gr.Button("新建对话")
                recent = gr.Radio(label="最近对话", choices=[], interactive=True)
            with gr.Column(scale=3):
                with gr.Accordion("新对话", open=False) as conversation_heading:
                    with gr.Row():
                        session_id = gr.Textbox(label="聊天会话 ID")
                        load = gr.Button("加载会话", scale=0)
                with gr.Row(elem_id="chat-task-toolbar", visible=False) as chat_task_toolbar:
                    status = gr.HTML(container=False, min_width=0, visible=False)
                    refresh_button = gr.Button("刷新", size="sm", variant="secondary", scale=0, elem_id="task-refresh")
                chat = gr.Chatbot(label="自然语言对话", height="clamp(380px, 68dvh, 820px)", sanitize_html=True)
                history = gr.State([])
                prompt = gr.Textbox(label="消息", placeholder="例如：用 Python 实现最小堆并编写测试")
                send_button = gr.Button("发送", variant="primary")
            with gr.Column(scale=2):
                gr.Markdown("### 当前任务")
                activity_log = gr.HTML(value=_activity_panel(), container=False, elem_id="task-activity")
                empty = gr.Markdown("在聊天中布置任务，进度和结果会显示在这里。")
                with gr.Accordion("查看其他运行", open=False):
                    lookup = gr.Textbox(label="运行 ID")
                    load_run = gr.Button("查看运行")
                run_id = gr.State("")
                with gr.Column(visible=False, elem_id="task-summary") as active:
                    with gr.Row(elem_id="task-actions"):
                        resume_button = gr.Button("恢复执行", size="sm", variant="primary", scale=0,
                                                  visible=False, elem_id="task-resume")
                    with gr.Group(visible=False) as pending_panel:
                        gr.Markdown("#### 待处理请求")
                        request_id = gr.Dropdown(label="选择请求", interactive=True)
                        pending_file = gr.Dropdown(label="待执行代码", interactive=True)
                        pending_preview = gr.Code(label="审批代码预览", language="python", interactive=False)
                        decision = gr.Radio([], label="操作", interactive=True)
                        response = gr.Textbox(label="回复或审批理由")
                        save = gr.Button("确认并继续", variant="primary")
                        with gr.Accordion("请求详情", open=False):
                            requests = gr.JSON()
                    receipt = gr.HTML(visible=False, container=False, elem_id="task-receipt")
                    with gr.Accordion("子任务与运行指标", open=False):
                        nodes = gr.Dataframe(headers=["节点", "Agent", "状态", "执行次数"], interactive=False)
                        metrics = gr.JSON()
                        workspace = gr.Textbox(label="产物目录", interactive=False)
                with gr.Accordion("工作区", open=True, visible=False) as workspace_panel:
                    workspace_note = gr.Markdown()
                    artifact = gr.Dropdown(label="文件", interactive=True, visible=False)
                    preview = gr.Code(label="文件预览", lines=16, max_lines=24, interactive=False,
                                      visible=False, buttons=["copy", "download"])
                workspace_timer = gr.Timer(value=1.5, active=False)

        chat_inputs = [prompt, session_id, run_id]
        chat_outputs = [history, session_id, run_id, prompt, recent]
        request_outputs = [requests, request_id, decision, pending_file, pending_preview, pending_panel]
        run_outputs = [chat, status, nodes, workspace, metrics, empty, active, resume_button, receipt,
                       chat_task_toolbar, conversation_heading, *request_outputs]
        file_inputs = [run_id, artifact]
        file_outputs = [workspace_panel, artifact, preview, workspace_note]
        for event in (send_button.click, prompt.submit):
            event(stream_activity(send, len(chat_outputs) + 1, show_chat=True), [*chat_inputs, history],
                  [*chat_outputs, chat, activity_log, workspace_timer], api_visibility="private").success(
                handle_errors(refresh), [run_id, history], run_outputs, api_visibility="private").then(
                handle_errors(update_workspace), file_inputs, file_outputs, preprocess=False, api_visibility="private")
        demo.load(handle_errors(recent_choices), outputs=recent, api_visibility="private")
        recent.input(handle_errors(open_recent), recent, chat_outputs[:-1], api_visibility="private").success(
            handle_errors(refresh), [run_id, history], run_outputs, api_visibility="private")
        new_chat.click(lambda: ([], "", "", "", recent_choices()), outputs=chat_outputs,
                       api_visibility="private").success(
            handle_errors(refresh), [run_id, history], run_outputs, api_visibility="private")
        load.click(handle_errors(load_chat), session_id, [history, run_id], api_visibility="private").success(
            handle_errors(refresh), [run_id, history], run_outputs, api_visibility="private")
        run_id.change(handle_errors(update_workspace), file_inputs, file_outputs, preprocess=False, queue=False, api_visibility="private")
        artifact.input(handle_errors(update_workspace), file_inputs, file_outputs, preprocess=False, queue=False, api_visibility="private")
        workspace_timer.tick(handle_errors(update_workspace), file_inputs, file_outputs, preprocess=False, queue=False,
                             show_progress="hidden", api_visibility="private")
        request_id.input(handle_errors(select_request), [run_id, request_id], request_outputs,
                         api_visibility="private")
        pending_file.input(handle_errors(select_code), [run_id, request_id, pending_file], pending_preview,
                           api_visibility="private")
        load_run.click(handle_errors(lambda value, messages: ((value or "").strip(), *refresh(value, messages))),
                       [lookup, history], [run_id, *run_outputs], api_visibility="private")
        refresh_button.click(handle_errors(refresh), [run_id, history], run_outputs, api_visibility="private").then(
            handle_errors(update_workspace), file_inputs, file_outputs, preprocess=False, api_visibility="private")
        resume_button.click(stream_activity(resume, len(run_outputs)), [run_id, history],
                            [*run_outputs, activity_log, workspace_timer], api_visibility="private").then(
            handle_errors(update_workspace), file_inputs, file_outputs, preprocess=False, api_visibility="private")
        save.click(stream_activity(decide, 1 + len(run_outputs)),
                   [run_id, request_id, decision, response, session_id],
                   [response, *run_outputs, activity_log, workspace_timer], api_visibility="private").then(
            handle_errors(update_workspace), file_inputs, file_outputs, preprocess=False, api_visibility="private")
    return demo


if __name__ == "__main__":
    build_app().launch(server_name="127.0.0.1", share=False, blocked_paths=[".env", "runs"], css=_TASK_PANEL_CSS)
