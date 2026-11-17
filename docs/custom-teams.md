# 自定义群聊角色与任务执行

> 文档核对：2026-11-18。JSON 支持自由定义 3–9 名成员；Markdown 仅解析课程内置三套名单。所有非 supervisor 成员都必须出现在生成计划中。
> 导航：[文档索引](README.md) · [当前架构](architecture.md) · [模型切换](llm-providers.md)。

当前实现：`src/application/scenarios.py`、`group_tasks.py`、`runs.py` 和 `src/ui/gradio_app.py`。总体架构见 [architecture.md](architecture.md)。

## 配置示例

```json
{
  "name": "算法交付团队",
  "agents": [
    {"id":"lead","role":"supervisor","title":"技术负责人","prompt":"规划任务并落实分析到实现的依赖"},
    {"id":"analyst","role":"researcher","title":"算法分析师","prompt":"比较候选算法，明确边界和接口"},
    {"id":"developer","role":"coder","title":"Python开发","prompt":"根据分析实现并运行单测","tools":["read_file","write_file","update_file","run_python","request_clarification"]},
    {"id":"qa","role":"verifier","title":"独立QA","prompt":"核对全部需求并运行独立测试","tools":["run_python"]}
  ]
}
```

保存为项目内 JSON，例如 `tasks/my-team.json`。顶层恰好包含 name、agents；成员必填 id、role、title、prompt，tools 可选。

- JSON 上限 64 KiB，UTF-8；不允许重复键和未知字段。
- 3–9 名 Agent，不含 human:user；恰好一个 supervisor、一个 verifier，至少一个 coder。
- ID 为小写字母开头的安全标识，最长 40 字符，唯一且不能使用受限设备名；内置角色名不能绑定为另一执行角色。
- 团队名最长 80 字符、title 最长 100、prompt 最长 4000，均为非空字符串。
- 多个不同成员可以映射到 coder/researcher；两个 verifier 或没有 supervisor 当前不支持。

## 身份不等于执行器

`id` 区分成员；`title/prompt` 提供岗位语义；`role` 复用 supervisor 规划、researcher 分析、coder 工具循环、verifier 独立验收。注册表保留具体成员和角色能力，按成员分配任务，不会把所有 coder 合并为一个 Agent。

工具必须在对应 role 的允许集合内。JSON 未指定 tools 时，coder 仅获基本文件操作和澄清，联网、Python、Git 等按需显式配置；coder 必须包含 write_file。verifier 默认 run_python，其文件读取由受控验收流程提供。prompt 不能赋予新工具或绕过审批。Researcher 当前为分析路径，不能仅通过改岗位名称获得网页工具循环。

## CLI

```bash
python -m src.cli.app create-scenario --config tasks/my-team.json
python -m src.cli.app conversations --run-id GROUP_ID
python -m src.cli.app send --run-id GROUP_ID --conversation CONVERSATION_ID --start-task --text "先比较算法，再实现负权最短路径并测试"
```

将 GROUP_ID 与 CONVERSATION_ID 替换为创建命令返回值。普通定向消息使用 `--to MEMBER_ID --text ...`，不触发任务。`--start-task` 面向整个群组，不带 --to。重试同一启动请求时复用 `--message-id`，避免重复执行。`--continue-latest` 或 `--continue-from RUN_ID` 可将同群已验收交付作为后续任务输入，二者互斥。

课程名单可通过 `--roles-file PATH` 或 `--archive PATH --scenario software|newsroom|fund` 导入。Markdown 文件上限 20 KiB，必须包含与内置 `software/newsroom/fund` 之一完全匹配的成员表和每个成员的 `text` 提示块；它不是任意 Markdown 角色解析器。通用自定义名单及工具配置请使用 JSON。

## Gradio

选择自定义角色模式，导入 JSON（或支持的课程 Markdown），打开群聊后提交自然语言任务。已保存设置可以创建新的独立群聊；最近会话可以打开原群聊。页面文案可能为英文，操作以当前页面为准。

## 生命周期与边界

1. 创建团队，持久化角色配置、群聊和用户到成员的私聊通道。
2. `group_tasks` 保存用户消息和幂等启动关联，生成任务配置。
3. `start_run(..., scenario_roles=roles)` 创建独立执行子运行。
4. Graph 规划、校验、执行、审批、验收、返工，结果回传原群聊。
5. 恢复执行使用子运行 ID；查群聊消息使用群组 ID。原角色配置保存在执行检查点中。

Agent 数量、Graph 节点数和并行上限是三个不同概念。当前自定义团队计划会校验：除 supervisor 外，每个成员 ID 都必须恰好作为计划中的执行分配出现；因此 3–9 人团队会有 2–8 个初始执行节点。运行中仍可在预算内委派子任务，实际并行只发生在依赖、输出和工作区都互不冲突的节点之间。若评测要求超过 9 人、多个 QA 或没有负责人，需要同时调整配置校验、规划约束和执行选择逻辑，不能只修改提示词。
