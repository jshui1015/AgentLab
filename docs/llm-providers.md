# HKGAI / DeepSeek 切换

> 文档核对：2026-11-18。DeepSeek 是当前推荐配置，HKGAI 继续兼容。两者共享客户端入口，但恢复运行必须使用检查点记录的原提供商。
> 导航：[文档索引](README.md) · [当前架构](architecture.md) · [自定义团队](custom-teams.md) · [模型切换](llm-providers.md)。

CLI chat、Gradio 和 Graph 共享 `LLM_PROVIDER`。Graph 内的编排、Researcher、Coder、Verifier 使用同一提供商。

本地 `.env` 保留 `AI_REVIEW_*`，另填写：

```dotenv
LLM_PROVIDER=deepseek
LLM_BASE_URL=https://api.deepseek.com
LLM_MODEL=<账户可用的模型 ID>
LLM_API_KEY=<本地填写新密钥>
```

显式 deepseek 只读 `LLM_*`；显式 hkgai 读取 `AI_REVIEW_*`。未配置 provider 时保留 AI_REVIEW 自动选择 HKGAI 的兼容行为。进程环境变量优先于 `.env`。

修改后重启 Gradio。普通聊天不强制 JSON；规划、动作、协商、Researcher 和验收显式使用 JSON，截断后仍沿用受控重试，不执行不完整动作。

新检查点记录提供商；恢复不匹配时拒绝并提示切回原提供商。旧检查点没有该字段时按 HKGAI 处理。密钥不写入检查点。

验证：`python -m unittest tests.test_provider_switch tests.test_hkgai tests.test_graph_performance tests.test_structured_planning tests.test_negotiation -q`

当前仓库已保存多组真实 DeepSeek 群聊任务与 Docker 验收结果，历史样例见 `archive/midterm-test-results.md`；该报告也明确记录了余额不足等失败现场。它不等于当前提交已重新跑完全部场景。HKGAI 的历史证据位于 `evidence/` 和 `archive/`。模拟响应回归不能冒充真实 API 验收。
