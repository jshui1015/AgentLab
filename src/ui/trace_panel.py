"""A collapsed operator view; does not modify current run or chat history."""
from datetime import datetime
from src.ui.run_summary import render_run_summary
from src.ui.error_cards import render_error_cards
from src.ui.trace_visual import render_trace_visual

def trace_view(run_id):
    if not run_id:
        return "<p>No task selected.</p>", [], render_error_cards({}), {}, render_trace_visual({})
    try:
        from src.application.traces import get_run_trace
        data = get_run_trace(run_id)
        summary = render_run_summary(data)
        rows = []
        for obs in data["observations"]:
            d = obs["data"]
            duration = obs["ended_at"] - obs["started_at"] if obs.get("ended_at") is not None else None
            rows.append([datetime.fromtimestamp(obs["started_at"]).isoformat(timespec="seconds"),
                         obs["kind"],d.get("actor_id",""),d.get("subtask_id",""),d.get("attempt"),
                         obs["name"],obs["status"],round(duration,3) if duration is not None and not d.get("duration_unknown") else None])
        details = {"timing_breakdown":data.get("timing_breakdown",{}), "input_tokens":data["input_tokens"],"output_tokens":data["output_tokens"],
                   "dependencies":data["dependencies"],"errors":data["errors"],"observations":data["observations"]}
        return summary, rows, render_error_cards(data), details, render_trace_visual(data)
    except Exception:
        return "<p>Execution details unavailable. Existing task controls remain available.</p>", [], render_error_cards({}), {}, render_trace_visual({})

def add_trace_panel(gr, run_id):
    with gr.Accordion("Execution details", open=False) as panel:
        summary = gr.HTML("<p>Select a task to inspect execution details.</p>")
        refresh = gr.Button("Refresh execution details", size="sm")
        with gr.Accordion("Failures", open=True):
            errors = gr.HTML(value=render_error_cards({}))
        with gr.Accordion("Task timeline", open=False):
            timeline = gr.Dataframe(headers=["Time","Kind","Agent","Node","Attempt","Operation","Status","Seconds"],
                                    interactive=False)
        with gr.Accordion("Calls and DAG dependencies", open=False):
            visual = gr.HTML(value=render_trace_visual({}))
        with gr.Accordion("Technical details", open=False):
            details = gr.JSON()
        timer = gr.Timer(value=3,active=False)
    outputs=[summary,timeline,errors,details,visual,timer]
    opened=gr.State(False)
    def update(selected):
        from src.application.runs import get_run_status
        values=trace_view(selected)
        try:running=bool(selected) and get_run_status(selected)['status'] not in {'SUCCEEDED','FAILED','CANCELLED'}
        except (OSError,ValueError):running=False
        return (*values,gr.Timer(value=5,active=running))
    refresh.click(update,run_id,outputs,show_progress="hidden",api_visibility="private")
    panel.expand(update,run_id,outputs,show_progress="hidden",api_visibility="private").then(lambda:True,outputs=opened,api_visibility="private")
    panel.collapse(lambda:(False,gr.Timer(active=False)),outputs=[opened,timer],api_visibility="private")
    timer.tick(update,run_id,outputs,show_progress="hidden",api_visibility="private")
    run_id.change(lambda selected,is_open:update(selected) if is_open else (*[gr.skip() for _ in range(5)],gr.Timer(active=False)),
                  [run_id,opened],outputs,show_progress="hidden",api_visibility="private")
