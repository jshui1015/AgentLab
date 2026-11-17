# Graph 工具与人工审批主链路

> 文档核对：2026-11-17。Coder、局部验收与最终 Verifier 共用受控 Python 执行；默认 risk 审查触发审批，显式 all 要求每次执行审批。人工等待不结束当前 attempt。
> 导航：[文档索引](README.md) · [当前架构](architecture.md) · [自定义团队](custom-teams.md) · [模型切换](llm-providers.md)。

动态 Graph 的 Coder 已通过岗位 2 `ToolExecutor` 执行工具。扩展动作包括 `update_file`、`delete_file`、`web_search`、`fetch_url`、`git_commit`、`git_push`。所有参数仍为字符串，动作解析器拒绝额外字段，模型不能自行提供审批 ID、身份或执行轮次。

## 运行与审批

先启动普通任务 JSON：

```bash
python -m src.cli.app run --task <项目内任务.json> --max-revisions 1
```

模型选择删除文件或 Git push 时，工具网关创建请求，节点和整体进入 `WAITING_APPROVAL`，保存安全检查点后正常退出（退出码 0）。随后：

```bash
python -m src.cli.app requests --run-id <运行ID>
python -m src.cli.app approve --run-id <运行ID> --request-id <请求ID>
# 或拒绝：
python -m src.cli.app reject --run-id <运行ID> --request-id <请求ID> --reason "拒绝原因"
python -m src.cli.app resume --run-id <运行ID>
```

批准/拒绝只保存决定。`resume` 才继续执行：

- PENDING：保持等待，复用请求 ID，不再调用模型生成动作。
- APPROVED：将原 Action 和原 request_id 交给 ToolExecutor 校验并执行，再把真实结果交回 Agent。
- REJECTED：不执行动作，把拒绝原因作为失败工具结果交给原 Agent，允许它调整后续行为。
- MISMATCH：不执行旧批准，针对当前动作和实际 Git 目标申请新的审批，再次等待。
- UNKNOWN：停止执行并标记需要人工核查；检查点阶段为 `unknown:<节点ID>`，禁止自动恢复。

## 持久状态与轮次

安全等待时，`checkpoint.sqlite` 的 `continuations` 保存原 Agent 对话、工具结果、动作步数、待处理 Action/request_id、可信 ExecutionContext 和持久工作区位置。恢复跳过重新协商，保持同一子任务和同一 attempt；等待和多次 resume 不消耗新执行尝试，也不重放已完成工具。

Coders 按任务、节点和 attempt 分配持久工作区，实际路径中的节点分量使用摘要以防路径注入，记录中的节点 ID 保持原值。原始输入只在首次执行时复制，工具层禁止修改声明输入。已验收产物由 WorkspaceManager 发布并记录摘要，下游继续只获取声明的有效依赖产物。

执行循环位于 `src/orchestration/tool_loop.py`；原单 Agent 和固定 team 入口保留旧循环，新工具若被用于旧入口会明确拒绝，而不会错误分派成 Python 执行。独立 Verifier 的工具权限仍限于原有文件审查和测试，不获得搜索、删除或 Git 工具。

**只有明确的审批等待可安全续执行。** 如果进程在实际工具处理期间中断，仍保留 `handler:<节点ID>`，禁止自动重放。外部动作可能已发生但结果尚未提交时不能保证恰好一次，需要人工核查。安全恢复只支持同一代码版本、工作目录及相容配置。

## Git 仓库与远端配置

每个 Coder attempt 使用自己的 Git 仓库，不操作项目本身的 Git 历史。Git 元数据存于工作区的同级 `repository.git`，不挂载到 Docker，宿主 Git 调用显式指定该元数据目录，避免向父仓库回退或运行模型生成的 hooks。

需要推送时，在本地 `.env` 或环境变量配置可信远端：

```dotenv
AGENTLAB_GIT_REMOTE=<SSH或HTTPS仓库地址，或本地bare仓库绝对路径>
```

默认空值，不配置 origin；此时 git_push 会返回工具错误，不发起远程写入。配置中的 HTTP(S) 地址不能内嵌用户名或密钥。新运行将远端配置保存到检查点元数据，恢复不随环境变化重配已有仓库。

push 审批除动作参数外，还绑定独立仓库路径、实际解析的远端和待推送提交 SHA。仓库、远端或提交变化时，旧批准失效，必须重新审批。不同节点、不同 attempt 的批准也不能互用。一次审批的执行记录由岗位 2 后端持久化并复用。

文件和 Git 元数据不在不同 Coder 节点之间共享。同一 Git 工作流宜放在一个 Coder 节点，避免多个节点生成不相关的仓库历史。文件交接仍通过声明产物完成。

## 测试与证据

```bash
python -m unittest discover -s tests -p test_graph_hitl.py -v
python -m unittest discover -s tests -v
```

专项测试使用独立 Python 进程、真实 CLI/Graph、岗位 2 服务和本地 bare Git 仓库；模型使用确定响应，不消耗额度。覆盖进程退出后批准恢复、只 push 一次、未批准等待、拒绝反馈、远端变化新审批、UNKNOWN、工具处理中断，以及 Git 元数据边界。

真实 HKGAI 验证运行 `58aa7ba9d1df4685b4cbc72ad8a2dc73`：模型生成 Git push 动作并等待审批；CLI 批准后完成一次向 runs 下本地 bare 仓库的推送。后续节点提出重复推送，CLI 拒绝后原因返回 Agent，继续完成局部及最终验收，整体 SUCCEEDED，3 个节点各执行一次。再次恢复完成任务后，push 执行记录仍为 1，远端引用不变。

证据见 [Graph HITL CLI JSON](evidence/graph-hitl-cli.json)。本次未向 GitHub 推送，不代表正式课程测试成绩。`answer` 和澄清后端命令仍可用，但本次新增的模型动作不包含主动澄清动作；Graph 模型发起澄清的完整链路需单独接入。

当前审批已扩展为[运行时目标策略](runtime-approval-policy.md)：write_file覆盖、update_file和git_commit均先审批；Git任务通常先等待commit批准，再单独等待push批准。原命令与恢复机制不变，历史仅push审批的证据不代表当前请求数量仍为1。
