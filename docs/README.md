# AgentLab 文档索引

核对日期：2026-11-18。本目录只保留与当前实现直接对应的说明；阶段交接、旧基线和历史验收报告已移至 [`archive/`](archive/README.md)。代码实现、自动化回归、真实端到端验收和合入 `main` 是不同状态。

[English README](../README.md) · [中文说明](../README-CN.md) · [历史归档](archive/README.md)

## 建议阅读顺序

1. [当前架构与实现边界](architecture.md)
2. [UI 与 CLI 用户指南](ui-cli-user-guide.md)
3. [自定义群聊角色与任务执行](custom-teams.md)
4. [模型提供商切换](llm-providers.md)
5. [统一 CLI](cli.md)

## 模型、聊天与输入

- [模型接口与 Agent 执行入口](model-interface.md)
- [DeepSeek](deepseek.md) · [HKGAI](hkgai.md)
- [自由对话](chat.md) · [自动联网查证](chat-research.md)
- [自然语言启动任务](natural-language-tasks.md)
- [授权本地文件与上传快照](chat-inputs.md)
- [Gradio 界面](gradio-ui.md)

## 运行、协作与验收

- [公共运行应用接口](application-runs.md)
- [动态任务图](graph.md) · [短流程和并行](graph-performance.md)
- [协商](negotiation.md) · [委派](delegation.md) · [委派权限](delegation-permissions.md)
- [独立 Agent 验收](agent-verification.md) · [有限返工](graph-revision.md)
- [消息路由](messaging.md) · [运行会话消息](run-messaging.md)
- [公共数据协议](public-protocol.md)
- [岗位 3 记忆模块](role3-memory.md) · [Memory Lab](role3-memory-lab.md) · [开发与集成记录](ROLE3_DEVELOPMENT.md)

## 人工交互、安全与恢复

- [人工请求 CLI](human-requests.md) · [Coder 主动澄清](coder-clarification.md)
- [Graph HITL 主链路](graph-hitl.md)
- [运行时文件与 Git 审批](runtime-approval-policy.md)
- [Python 执行快照审批](python-execution-approval.md)
- [一次性限范围权限](one-action-permissions.md)
- [SQLite 检查点与恢复](checkpoints.md)
- [运行事件与跨恢复指标](run-events-metrics.md)

## 中期评测、证据与历史材料

- [测试总报告](test-results-summary.md)：中期验收、经验闭环、耗时对照、真实浏览器和隐藏缺陷。
- [中期测试结果](midterm-test-results.md)：六条真实 DeepSeek 参考运行的结果、[已发布成果文件](evidence/midterm-deliverables/README.md)、限制与失败现场；不是当前版本的完整复测。


- `evidence/`：不可改写的运行证据和可控测试记录；每份证据只证明其记录的提供商、提交状态和场景。
- `examples/`：配置示例，不是运行证据。
- [`archive/`](archive/README.md)：旧分工书、交接文档、阶段报告和已被当前专题取代的早期说明。

默认四个执行角色不是固定四名 Agent。JSON 团队支持 3–9 名 Agent，并可让多个成员映射到同一执行角色；人数、Graph 节点数和并行度互不等价。CLI 与 Gradio 共用 application 层；群聊 ID 与任务子运行 ID 也不能混用。

- [自然语言交互改造与验证记录](conversation-interaction.md)
- [对话路由修复与软件组续作稳定性提升（2026-12-11）](runtime-routing-and-software-stability-20261211.md)
