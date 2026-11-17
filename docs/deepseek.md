# DeepSeek 模型入口

> 文档核对：2026-11-18。当前专题说明；整体入口、动态团队、模型选择与安全边界见架构总览。
> 导航：[文档索引](README.md) · [当前架构](architecture.md) · [自定义团队](custom-teams.md) · [模型切换](llm-providers.md)。

DeepSeek 已接入共享应用层，可供 Gradio、CLI 聊天及多 Agent Graph 使用，不再仅限旧单 Agent 演示。配置优先级见 [模型切换](llm-providers.md)。

```dotenv
LLM_PROVIDER=deepseek
LLM_BASE_URL=https://api.deepseek.com
LLM_MODEL=<账户可用模型ID>
LLM_API_KEY=<本地填写>
```

保留原有 AI_REVIEW_*；切回 hkgai 后重启应用。切换不能使旧任务静默改用另一提供商：恢复必须匹配检查点记录的 provider；旧检查点按 HKGAI 处理。

```bash
python -m src.cli.app chat
python -m src.cli.app run --task tasks/fibonacci.json
python -m src.ui.gradio_app
```

`DeepSeekClient.complete` 不强制 JSON；`complete_json` 用于意图、规划、动作、协商和验收。截断异常与 HKGAI 共用重试条件，完整响应通过后端校验后才可执行工具。重试由调用方按预算控制，不是任意网络错误无限重试。

旧 `python -m src.cli.main --agent deepseek` 保留单 Agent 演示，不能代表完整 Graph 的安全和验收路径。不要将该入口的固定任务限制归纳为当前系统限制。

HTTP 错误仅显示经过清理的状态和说明。配置密钥不进入文档、检查点或日志；不要粘贴到聊天、命令行参数或证据中。

**验证边界：** 提供商切换有可控响应回归，仓库也保存了真实 DeepSeek 群聊任务、Docker 执行与独立验收记录；见 [历史期中测试报告](archive/midterm-test-results.md)。这些记录含成功与 HTTP 402 失败现场，不代表当前提交已重新跑完全部场景。配置模型 ID 必须使用账户实际可用值，不保证客户端默认名称适用于所有账户。
