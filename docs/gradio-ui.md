# Gradio UI

UI 在 `src/ui/gradio_app.py`，通过现有 application 层复用任务、聊天、审批与工作区接口。依赖与 CLI 分开安装，避免未使用 UI 的环境强制安装 Gradio。

```bash
python -m pip install -r requirements-ui.txt
python -m src.ui.gradio_app
```

默认访问 `http://127.0.0.1:7860`，绑定本机且关闭公开分享。请先按 README 配置本地 `.env` 和 Docker；发送聊天或启动任务会调用真实 HKGAI 并消耗额度。

现有界面提供自然语言聊天和任务执行、会话历史、实时执行活动、任务状态、澄清回复、批准/拒绝、从安全检查点恢复，以及声明产物和待审批 Python 快照预览。用户决定只写审批库，恢复后由 Graph 和 ToolExecutor 重新校验目标、权限与执行记录。

工作区预览位于 `src/application/workspace.py`：只展示运行声明文件及审批快照，校验当前运行范围、路径、摘要和文件大小。旧运行尚无检查点时显示准备状态。直接文件服务阻止 `.env` 与原始 `runs` 目录；页面通过应用层读取经过校验的内容。

验证：`python -m unittest tests.test_ui_workspace -v`。这组测试验证应用层文件范围与审批代码预览，不等同于浏览器视觉验收或完整真实模型 UI 评测。
