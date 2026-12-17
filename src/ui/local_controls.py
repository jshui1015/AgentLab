"""First-run guidance and explicit, local deployment controls."""
from html import escape
import re
import subprocess
import sys

from src.application import deployments, preflight, runs
from src.application.app_controls import delivery_text
from src.application.local_files import _local_client
from src.evaluation.validation_summary import deployable


def add_setup(gr, demo):
    with gr.Accordion("Environment", open=False) as panel:
        details = gr.Markdown()
        launch = gr.Button("Open Docker Desktop", size="sm", visible=False)
        prepare = gr.Button("Download missing images", size="sm", visible=False)
        refresh = gr.Button("Check again", size="sm")
        notice = gr.Markdown()

    def check():
        state = preflight.check()
        ready = state["configured"] and state["engine"] and not state["missing"]
        lines = [f'Python {state["python"]} · Gradio {state["gradio"]}']
        if state["configured"]:
            lines.append(f'**{state["provider"]}** · Key configured, connection untested.')
        else:
            lines.append("Set a model key in **AgentLab → 配置 DeepSeek…** in the Mac menu bar."
                         if sys.platform == "darwin" else "Configure the model provider and API key in .env.")
        show_open = not state["engine"] and state["cli"] and sys.platform == "darwin"
        if not state["engine"]:
            lines.append("Start Docker Desktop to run code and browser checks." if state["cli"] else
                         "Install [Docker Desktop](https://www.docker.com/products/docker-desktop/) for code and browser checks.")
        elif state["missing"]:
            lines.append("Docker ready. Download missing images (may take several minutes) · " +
                         ", ".join(f"`{image}`" for image in state["missing"]))
        else:
            lines.append("Docker · Python and browser images ready.")
        return (gr.update(label="Environment · " + ("Ready" if ready else "Setup needed")),
                "\n\n".join(lines), gr.update(visible=bool(state["missing"])), gr.update(visible=show_open))

    def setup(open_docker):
        def invoke(request: gr.Request):
            try:
                return preflight.prepare(getattr(request.client, "host", None), open_docker=open_docker)
            except (OSError, ValueError) as exc:
                raise gr.Error(str(exc)) from exc
        return invoke

    args = dict(outputs=[panel, details, prepare, launch], api_visibility="private", show_progress="hidden")
    demo.load(check, **args)
    refresh.click(check, **args)
    for button in (prepare, launch):
        button.click(setup(button is launch), outputs=notice, api_visibility="private",
                     concurrency_limit=1).then(check, **args)


def applications():
    """Read saved deployments, newest first. Never launch or probe the whole fleet."""
    base = runs.PROJECT_ROOT / "runs"
    items = []
    if not base.is_dir():
        return []
    for root in base.iterdir():
        if root.is_symlink() or not re.fullmatch("[0-9a-f]{32}", root.name):
            continue
        path = root / ".deployment" / "state.json"
        try:
            if path.parent.is_symlink() or path.is_symlink() or not path.is_file():
                continue
            state = deployments.status(root.name, inspect_container=False)
            if state.get("status") not in {"STARTING", "STOPPED", "FAILED", "RUNNING", "UNAVAILABLE"}:
                continue
            title = state.get("entry") or state.get("kind") or "App"
            label = f'{title} · {root.name[:8]} · {state["status"].title()}'
            items.append((path.stat().st_mtime_ns, label, root.name))
        except (OSError, ValueError):
            continue
    return [(label, identity) for _, label, identity in sorted(items, reverse=True)]


def manage(action, selected, host):
    if not _local_client(host):
        raise ValueError("Manage applications from the computer hosting AgentLab.")
    if selected not in {identity for _, identity in applications()}:
        raise ValueError("Select a saved application first.")
    if action in {"start", "restart"} and not deployable(runs.get_run_status(selected)):
        raise ValueError("Application verification failed.")
    return {"start": deployments.start, "stop": deployments.stop, "restart": deployments.restart}[action](selected)


def add_applications(gr):
    with gr.Accordion("Applications", open=False) as panel:
        selected = gr.Dropdown(label="Saved deployments", choices=[], interactive=True)
        detail = gr.Markdown("No saved applications.")
        with gr.Row():
            start = gr.Button("Start", size="sm", min_width=60, interactive=False)
            stop = gr.Button("Stop", size="sm", min_width=60, interactive=False)
            restart = gr.Button("Restart", size="sm", min_width=60, interactive=False)
        refresh = gr.Button("Refresh applications", size="sm")

    def update(identity):
        choices = applications()
        if identity not in {i for _, i in choices}:
            identity = None
        text = "Choose an application to check its current status." if choices else "No saved applications."
        running = can_start = False
        if identity:
            try:
                state = deployments.status(identity, force=True)
                running = state.get("status") == "RUNNING"
                can_start = deployable(runs.get_run_status(identity))
                text = f'**{escape(state["status"].title())}** · {identity[:8]}\n\n'
                if not can_start:
                    text += "Delivery failed verification."
                elif state.get("status") in {"UNAVAILABLE", "FAILED"}:
                    text += "Check Docker and the task’s delivery details, then retry."
                else:
                    text += delivery_text(state)
                choices = applications()
            except (OSError, ValueError, KeyError):
                text = "Cannot read the selected application."
        return (gr.update(choices=choices, value=identity), text,
                gr.update(interactive=can_start and not running), gr.update(interactive=running),
                gr.update(interactive=can_start and running))

    args = dict(inputs=selected, outputs=[selected, detail, start, stop, restart], api_visibility="private")
    gr.on([panel.expand, selected.input, refresh.click], update, **args, trigger_mode="always_last")

    def command(action):
        def invoke(identity, request: gr.Request):
            try:
                manage(action, identity, getattr(request.client, "host", None))
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                raise gr.Error("Could not change application state. Refresh and check Docker and verification.") from exc
            return update(identity)
        return invoke

    for action, button in (("start", start), ("stop", stop), ("restart", restart)):
        button.click(command(action), **args, concurrency_id="app-management", concurrency_limit=1)
