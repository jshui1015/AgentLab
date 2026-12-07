# 新任务提交状态误报修复（2026-12-06）

运行 ID 在首份规划检查点写出前就会通过 on_started 传给前端。后台部署/状态回调提前查询时，原实现会抛出“运行尚无可查询快照”，由 Gradio 显示成错误。另外，流式提交首帧没有重置上一任务的失败状态。

现在使用专门的 RunPreparing 状态区分正常准备与真正异常。UI 在新请求第一帧显示 Preparing，取得运行 ID 后显示 Running；规划无检查点时展示准备提示并继续轮询，不尝试部署。关闭自动部署时也能处理此阶段。运行状态接口对无效 ID、损坏 SQLite 和实际失败的严格校验保留。

真正的请求异常继续显示 Failed；提交失败经过后续刷新仍保留错误，不会被准备状态覆盖。界面私有的错误标志不传给 Chatbot 展示。

验证：81 项回归全部通过，包括实际 Gradio 6.32.0 的注册回调和输出数量、无检查点刷新、部署回调、首帧重置旧失败、on_started 早于检查点、关闭自动部署、真实请求失败与损坏检查点。没有启动新的模型任务，也没有执行浏览器截图验收。

```powershell
$env:AGENTLAB_EXTENDED_UI_TESTS = '1'
python -m unittest tests.test_ui_submission tests.test_ui_workspace tests.test_live_activity tests.test_deployments tests.test_application_runs tests.test_performance_observation tests.test_app_controls tests.test_semantic_app_controls -q
```

证据：`docs/evidence/ui-submission-state-20261206/summary.json`。没有重启用户正在运行的 Gradio；旧进程需要在当前任务结束后重启以加载修复。
