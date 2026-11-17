# HKGAI / DeepSeek 切换

> 文档核对：2026-11-17。本页描述切换实现，不宣称真实 DeepSeek 验收完成。测试和环境限制仅对应上一轮记录，不是对当前本机环境的自动探测。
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

上一轮已完成配置/客户端/Graph 相关回归，未完成真实 DeepSeek 端到端；当时本机仍为 HKGAI 配置，执行环境无法访问 Docker socket。本页不据此断言今天的本机配置或权限。不要将模拟响应测试记为真实 API 验收。
