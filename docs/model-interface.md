# 模型接口与 Agent 执行入口

> 文档核对：2026-11-17。当前专题说明；整体入口、动态团队、模型选择与安全边界见架构总览。
> 导航：[文档索引](README.md) · [当前架构](architecture.md) · [自定义团队](custom-teams.md) · [模型切换](llm-providers.md)。

## 当前接口

- `src/llm/client.py`：基础 `ModelClient.complete(messages) -> str` 协议。
- `src/llm/hkgai.py`、`deepseek.py`：真实 HTTP 客户端，额外提供 `complete_json` 和 `retry_truncated_json`。
- `src/orchestration/runtime.py:create_agent`：按已验证的模式和配置创建 Agent。公共聊天与 Graph 选择 settings.provider。
- `src/agents/json_agent.py`：维护节点模型历史，构造观察、请求结构化动作并做有预算的修正。
- `src/llm/actions.py`：严格解析动作和参数，不使用 eval；工具层继续检查实际路径、权限及执行目标。

普通聊天使用 complete；意图路由、计划、工具动作、协商和验收使用显式 JSON。真实客户端共用截断/空响应条件，兼容旧 HKGAI 异常名。脚本化客户端保留 complete 兼容路径，不能冒充真实模型证据。

## 执行链

当前主入口为 `src.cli.app` 和 `src.ui.gradio_app` → application → Graph → Coder/Verifier → ToolExecutor → 安全策略与工具。旧 `src.cli.main` 的 run_demo 与 mock/json-mock 是开发和兼容演示，不代表当前多 Agent 执行器。

finish 只是完成声明；Graph 的最终成功还需要产物检查和独立验收。失败工具结果可交回 Agent，审批或澄清保存 continuation，安全恢复后继续原轮次。

## 配置与验证

[模型切换](llm-providers.md) 定义 LLM_PROVIDER、LLM_* 与 AI_REVIEW_* 的优先级。AGENTLAB_AGENT 只用于相应旧演示入口，不覆盖统一应用的提供商选择。

```bash
python -m src.cli.main --agent mock
python -m src.cli.main --agent json-mock
python -m unittest tests.test_provider_switch tests.test_hkgai tests.test_structured_planning -v
```

mock 不做模型推理；json-mock 经动作解析器但仍是预设响应，Python 动作可需要真实 Docker。单元测试通过不代表账户配置、模型效果或真实 DeepSeek 完整链路已验证。
