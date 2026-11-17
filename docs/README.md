# AgentLab 文档索引

核对日期：2026-11-17。先读当前架构，再按专题操作。文档描述当前工作区；代码实现、回归通过、真实端到端通过、合入 main 是不同状态。

[English README](../README.md) · [中文说明](../README-CN.md)

## 阅读原则

- 默认四角色不是固定四人限制；自定义团队支持 3–9 名 Agent，并受角色结构限制。
- CLI 与 Gradio 共用 application；群聊创建和任务子运行分开持久化。
- HKGAI / DeepSeek 接线状态不等于二者均已真实验收；历史证据只覆盖对应场景。
- 历史交接、课程材料和 JSON 验收证据不重写为最新结果；原任务规格保持不变。

## 架构与开始使用

- [当前架构与实现边界](architecture.md)
- [自定义群聊角色与任务执行](custom-teams.md)
- [HKGAI / DeepSeek 切换](llm-providers.md)
- [Gradio interface](gradio-ui.md)
- [统一 CLI](cli.md)

## 模型、聊天与输入

- [模型接口与 Agent 执行入口](model-interface.md)
- [HKGAI 配置与运行](hkgai.md)
- [DeepSeek 模型入口](deepseek.md)
- [自由对话 CLI](chat.md)
- [自然语言启动全新任务](natural-language-tasks.md)
- [自然语言任务读取已授权文件](chat-inputs.md)
- [聊天自动联网查证](chat-research.md)

## 运行、协作与验收

- [公共运行应用接口](application-runs.md)
- [动态任务图](graph.md)
- [Graph 短流程与独立节点并行](graph-performance.md)
- [Agent协商动作](negotiation.md)
- [主动创建与委派子任务](delegation.md)
- [委派授权策略](delegation-permissions.md)
- [通用 Agent 验收](agent-verification.md)
- [动态入口有限返工](graph-revision.md)
- [Agent注册表和消息路由](messaging.md)
- [Graph 运行会话与人类消息](run-messaging.md)

## 安全、人工交互与恢复

- [人工请求与审批 CLI](human-requests.md)
- [Coder 执行中主动澄清](coder-clarification.md)
- [Graph 工具与人工审批主链路](graph-hitl.md)
- [运行时审批策略：已有文件变更与Git提交](runtime-approval-policy.md)
- [Python 执行快照审批](python-execution-approval.md)
- [一次性、限范围权限申请](one-action-permissions.md)
- [SQLite检查点与恢复（安全边界版）](checkpoints.md)
- [检查点事件与跨恢复指标](run-events-metrics.md)

## 历史基线、演示与交接

- [公共数据协议 v1.0](public-protocol.md)
- [AgentLab 联调接口规范 v1](AgentLab_联调接口规范_v1.md)
- [AgentLab 多 Agent 协作项目分工认领书](AgentLab_四人分工认领书.md)
- [岗位 1 交接文档：公共协议、任务调度与 Agent 协作](role1-handoff.md)
- [岗位 2：工具、沙箱与人工审批接口说明](role2-tools-sandbox-approval.md)
- [岗位4交接：跨恢复指标与真实Git审批复测](role4-metrics-handoff.md)
- [统一 CLI 真实 HKGAI 验证记录](hkgai-cli-validation.md)
- [HKGAI真实集成验证报告](hkgai-integration-report.md)
- [最小三Agent协作](collaboration.md)
- [通用任务入口](generic-tasks.md)
- [Mock Agent 的第一条执行链](mock-agent.md)

## 实测证据

`evidence/` 保存各次真实和可控测试记录，保留原始运行 ID、参数、结果及验证边界。重点参见 [结构化协作规划](evidence/structured-planning-real.json)、[短流程性能](evidence/real-short-algorithm-performance.json)、[群聊任务启动](evidence/group-task-launch-real.json)。不因为文档更新改写历史证据。
