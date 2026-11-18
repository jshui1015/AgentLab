"""Memory controls and process inspection within the existing Gradio app."""
from src.application import memory_lab, runs


def add_memory_panel(gr, run_id, history, refresh, run_outputs):
    def compare_task(lesson, backend):
        try:
            yield from memory_lab.compare_demo(lesson, execution="deepseek_test" if backend == "DeepSeek Test" else "scripted_offline")
        except (ValueError, OSError) as exc:
            raise gr.Error(str(exc)) from exc

    def inspect(identity):
        try:
            trace = memory_lab.memory_trace(identity.strip())
            return memory_lab.trace_markdown(trace), trace
        except (ValueError, OSError) as exc:
            raise gr.Error(str(exc)) from exc

    def actual_task(path, enabled):
        try:
            return memory_lab.run_configured_task(path, enabled)
        except (ValueError, OSError) as exc:
            raise gr.Error(str(exc)) from exc

    def replay(study_id):
        try:
            return memory_lab.load_comparison(study_id)
        except (ValueError, OSError) as exc:
            raise gr.Error(str(exc)) from exc

    with gr.Accordion("Memory Lab", open=False, elem_id="memory-lab"):
        gr.Markdown("### How Memory Enters a Task\n"
                    "The offline demo uses a **scripted model**. Both groups use the same input and initial memory snapshot to show how the workflow retrieves, injects, and saves experiences. "
                    "DeepSeek Test calls the configured API. Both groups may succeed. One comparison cannot establish a general performance gain.")
        lesson = gr.Textbox(label="Example Experience (This Experiment Only)", value=memory_lab.DEFAULT_LESSON, lines=2,
                            elem_id="memory-lesson")
        backend = gr.Radio(["Offline Script", "DeepSeek Test"], value="Offline Script", label="Comparison Mode")
        gr.Markdown("DeepSeek Test uses the local NLP_TEST_* settings. Each group can make up to 12 requests with up to 2,048 output tokens per request.")
        compare = gr.Button("Run Memory Comparison", variant="primary", elem_id="memory-compare")
        phase = gr.Markdown("Ready. Enter an example experience, then compare memory off and on.", elem_id="memory-phase")
        results = gr.Dataframe(headers=["Memory", "Status", "Successful Subtasks", "Execution Attempts", "Experiences Retrieved", "Experiences Saved", "Active Time (s)"],
                               datatype=["str", "str", "number", "number", "number", "number", "number"],
                               interactive=False, elem_id="memory-results")
        trace_view = gr.Markdown(elem_id="memory-trace")
        with gr.Accordion("Experiment Records and Outputs", open=False):
            details = gr.JSON(label="Run IDs, Outputs, and Memory Events", elem_id="memory-details")
        compare.click(compare_task, [lesson, backend], [phase, results, trace_view, details], api_visibility="private")
        saved_study = gr.Textbox(label="Saved Experiment ID", placeholder="Enter an experiment ID to replay both results without API calls")
        replay_button = gr.Button("Load Saved Comparison (No API Calls)")
        replay_button.click(replay, saved_study, [phase, results, trace_view, details], api_visibility="private")

        with gr.Accordion("Live Model Tests and Existing Runs", open=False):
            gr.Markdown("Live tests read NLP_TEST_* settings from your local `.env` file. Handle approvals in the original task panel. "
                        "Set the API key in your local configuration.")
            choices = [str(path.relative_to(runs.PROJECT_ROOT)) for path in sorted((runs.PROJECT_ROOT / "tasks").glob("*.json"))]
            task = gr.Dropdown(choices=choices, value="tasks/word_count.json" if "tasks/word_count.json" in choices else None,
                               label="Task Configuration", interactive=True)
            enabled = gr.Checkbox(value=True, label="Enable Agent Memory")
            launch = gr.Button("Run Live Model Test")
            launch.click(actual_task, [task, enabled], [run_id, trace_view, details], api_visibility="private").success(
                refresh, [run_id, history], run_outputs, api_visibility="private")
            identity = gr.Textbox(label="Existing Run ID", placeholder="Enter a run ID to inspect memory activity or refresh it after resuming")
            inspect_button = gr.Button("View Memory Activity")
            inspect_button.click(inspect, identity, [trace_view, details], api_visibility="private")
