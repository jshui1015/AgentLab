"""Memory controls and process inspection within the existing Gradio app."""
from src.application import memory_lab, runs


def add_memory_panel(gr, run_id, history, refresh, run_outputs):
    def compare_task(lesson, backend):
        try:
            yield from memory_lab.compare_demo(lesson, execution="deepseek_test" if backend == "DeepSeek 测试" else "scripted_offline")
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

    with gr.Accordion("Memory Lab · 记忆过程与对照", open=True, elem_id="memory-lab"):
        gr.Markdown("### 查看新记忆如何进入任务\n"
                    "离线演示使用**脚本模型**，两组读取同一输入和初始记忆快照，展示实际 Graph 的检索、上下文注入和经验写回。"
                    "选择 DeepSeek 测试会实际调用测试 API。两组都完成任务也是有效结果，单次对照不能证明普遍提升。")
        lesson = gr.Textbox(label="示例经验（仅写入本次隔离实验）", value=memory_lab.DEFAULT_LESSON, lines=2,
                            elem_id="memory-lesson")
        backend = gr.Radio(["离线脚本", "DeepSeek 测试"], value="离线脚本", label="对照方式")
        gr.Markdown("DeepSeek 测试仅读取本地 NLP_TEST_* 配置，每组最多 12 次请求，每次最多 2048 个输出 token。")
        compare = gr.Button("运行记忆对照", variant="primary", elem_id="memory-compare")
        phase = gr.Markdown("准备就绪：添加一条经验，再比较关闭与开启记忆的过程。", elem_id="memory-phase")
        results = gr.Dataframe(headers=["Memory", "状态", "成功子任务", "执行次数", "命中经验", "写回经验", "活跃耗时(s)"],
                               datatype=["str", "str", "number", "number", "number", "number", "number"],
                               interactive=False, elem_id="memory-results")
        trace_view = gr.Markdown(elem_id="memory-trace")
        with gr.Accordion("实验记录与产物", open=False):
            details = gr.JSON(label="运行 ID、实际产物和记忆事件", elem_id="memory-details")
        compare.click(compare_task, [lesson, backend], [phase, results, trace_view, details], api_visibility="private")
        saved_study = gr.Textbox(label="已保存的实验 ID", placeholder="粘贴实验 ID 回放两组结果，不调用 API")
        replay_button = gr.Button("加载已保存对照（不调用 API）")
        replay_button.click(replay, saved_study, [phase, results, trace_view, details], api_visibility="private")

        with gr.Accordion("真实模型测试与已有运行", open=False):
            gr.Markdown("真实测试仅读取本地 `.env` 的 NLP_TEST_* 配置。遇到人工审批时，在原任务面板处理；"
                        "密钥不填写在此页面。")
            choices = [str(path.relative_to(runs.PROJECT_ROOT)) for path in sorted((runs.PROJECT_ROOT / "tasks").glob("*.json"))]
            task = gr.Dropdown(choices=choices, value="tasks/word_count.json" if "tasks/word_count.json" in choices else None,
                               label="任务配置", interactive=True)
            enabled = gr.Checkbox(value=True, label="开启 Agent 私有记忆")
            launch = gr.Button("运行真实模型测试")
            launch.click(actual_task, [task, enabled], [run_id, trace_view, details], api_visibility="private").success(
                refresh, [run_id, history], run_outputs, api_visibility="private")
            identity = gr.Textbox(label="已有运行 ID", placeholder="输入运行 ID 查看或恢复后刷新记忆过程")
            inspect_button = gr.Button("查看记忆过程")
            inspect_button.click(inspect, identity, [trace_view, details], api_visibility="private")
