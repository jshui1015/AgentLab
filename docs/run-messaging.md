# Graph 运行会话与人类消息

> 文档核对：2026-11-17。群组 ID 查询群聊，关联子运行 ID 查询任务、审批及恢复。群组成员和执行角色分离，详见自定义团队配置。
> 导航：[文档索引](README.md) · [当前架构](architecture.md) · [自定义团队](custom-teams.md) · [模型切换](llm-providers.md)。

`conversations / messages / send` 操作某个 Graph 运行中的会话，与独立的 `chat` 自由对话分开。CLI 直接调用 `src/application/messaging.py`，不在终端层解析或修改检查点。

## 新运行中的会话

默认 Graph 注册 `human:user` 并建立 5 个会话：一个人类与 supervisor/researcher/coder/verifier 的群聊，以及人类与每个 Agent 的独立私聊。自定义团队则按实际成员创建群聊与私聊，不固定为 5 个会话。`MessageRouter.conversations(actor_id)` 只返回该身份所属会话。

旧运行保持原检查点的成员和会话，不自动添加人类或迁移历史。旧运行没有人类会话时，命令会明确提示启动新任务。

```bash
python -m src.cli.app run --task tasks/python_heap.json
python -m src.cli.app conversations --run-id <运行ID> --actor human:user
python -m src.cli.app messages --run-id <运行ID> --actor human:user --conversation <会话ID>
```

`messages` 只展示当前身份发送或收到的消息。即使属于群聊，也不能读取仅发给其他成员的消息；私聊不自动复制到群聊。

## 向 Agent 发送消息

```bash
# 在 conversations 输出中选择 human:user 与 coder 的 direct 会话
python -m src.cli.app send --run-id <运行ID> --actor human:user --conversation <Coder私聊ID> --to coder --text "请优先检查空堆异常和重复值"

# 群聊中显式指定多个接收者，重复使用 --to
python -m src.cli.app send --run-id <运行ID> --conversation <群聊ID> --to coder --to verifier --text "请分别实现并独立检查边界情况"
```

API 和 CLI 均只允许 `human:user`，`--actor coder` 会被拒绝。这是可信本地用户身份约定，不是多用户登录认证。接收者必须显式指定、不能重复且必须属于所选会话；消息不能为空。

消息的发送身份和总任务 ID 由运行时绑定，接收者、正文和成员权限仍经 Router 校验。每次发送创建新的 UUID，不修改已有消息。

## 写锁与投递时机

查询调用 `read_run_checkpoint()` 的 SQLite 只读逻辑，不初始化 CheckpointStore，不调用模型，也不创建检查点或锁文件。

发送只能在 `phase=safe` 且 Graph 已释放运行锁时完成，例如审批等待后程序已退出。Graph 正在执行时，即使最近保存的是 safe，发送仍会因运行锁占用而失败，不覆盖活跃进程的状态。不安全 handler、delegation、UNKNOWN 现场均拒绝写入。

发送先检查已有状态，再持有 Graph 使用的同一把锁，在锁内重新加载最新检查点，只更新 `negotiation.router`。任务结果、工具续执行状态、协商决定和其他元数据保留。检查点缺失或损坏时明确报错，不创建空数据库；符号链接和越界检查点路径也被拒绝。

消息不会自动唤醒 Agent，也不会改变计划、依赖、审批参数或触发已完成节点重跑。已完成运行可以保存消息用于记录，但不会因此产生新回答。

希望影响后续执行时，可在任务安全暂停后发送消息，再处理审批并调用：

```bash
python -m src.cli.app resume --run-id <运行ID>
```

## Agent 可见上下文

`Negotiator.visible_messages()` 遍历该 Agent 所属的全部会话，按总任务 ID 过滤，再按时间和消息 ID 排序。协商、Researcher 处理和 Verifier 的证据构造复用这份授权历史。

审批暂停后的 Coder 工具循环也会接收新的授权消息，并记录已经投递的消息 ID，避免重复注入。给 Coder 的私聊不会进入 Verifier 的上下文。新增消息只影响后续模型决策，不改写已经保存、尚待执行的动作；需要改变待审批操作时，应先拒绝旧请求，再继续。

这套命令不是实时聊天服务，不保证收到消息后立即获得 Agent 回复。普通连续问答仍使用 `python -m src.cli.app chat`。

## 公共应用接口

```python
list_conversations(run_id, actor_id="human:user")
list_visible_messages(run_id, actor_id, conversation_id)
send_message(run_id, actor_id, conversation_id, recipient_ids, content)
```

`application.runs.get_run_workspace(run_id)` 提供已校验的运行目录，`read_run_checkpoint(run_id)` 提供只读、已校验的检查点快照。

## 验证

```bash
python -m unittest tests.test_messaging -v
python -m unittest tests.test_application_messaging -v
python -m unittest tests.test_cli_messaging -v
python -m unittest discover -s tests -v
```

专项测试覆盖成员访问、私聊和定向群聊隔离、身份防冒充、持久化与写锁、只读查询、旧运行提示、损坏快照，以及消息进入恢复后的协商上下文。跨进程 Graph 测试另覆盖新运行的 5 个会话、审批暂停后私聊投递、旧运行恢复不迁移。

当前全量 217 项测试通过，包含真实 Docker 和本地 Git 测试；本次消息功能的测试使用确定模型响应，未新增真实 HKGAI 调用。

## Start a task from an existing group

List conversations for a saved run and choose its group conversation. Use a
safe checkpoint, such as a completed run.

```powershell
python -m src.cli.app conversations --run-id <source-run-id>
python -m src.cli.app send --run-id <source-run-id> --conversation <group-id> --start-task --text "Compare Dijkstra and Bellman-Ford, then implement and independently test shortest paths with negative edges in Python."
python -m src.cli.app messages --run-id <source-run-id> --conversation <group-id>
```

The command prints a task message ID before making model calls. To retry or
synchronize receipts, repeat the same command with `--message-id <printed-id>`
and the same text. The source checkpoint records the request and linked run ID
before execution. The linked run records its group origin in checkpoint metadata
and in the Graph report. Use the linked run ID for approvals and resume.
The original group receives status receipts and, on success, the deliverable names.

Private conversations are ineligible. Ordinary messages still use `--to`.
If a process stops after reserving a run directory but before saving its first
checkpoint, inspect that run directory before deciding how to recover.

## Course scenario roles

Use the course archive to create a group with the scenario's four named agents
and their supplied role prompts.

```powershell
python -m src.cli.app create-scenario --archive "$HOME/Downloads/Mid_Test.zip" --scenario software
```

Choose `software`, `newsroom`, or `fund`. Use the printed group run and
conversation IDs with the existing `send --start-task` command. Plans,
negotiation messages, and execution records use the scenario agent IDs. Tool
permissions are assigned by the runtime. Git operations still follow the
existing approval policy. Standalone runs use the default agent team.

Use the same group IDs to submit subsequent tasks. The group preserves its
roster and launch history. Each task has its own workspace and checkpoint;
previous task files are not automatically carried into the next workspace.


To continue the latest verified task in the same group, send the new task with
`--start-task --continue-latest`. The group receipt identifies the source run.
The new run freezes its declared, verified artifacts under `previous/` and
receives recent group-wide messages. Use the same option when retrying the same
message ID. Explicit text inputs can be added in the new request. Data written
outside the previous task's declared and verified outputs is not carried over.

Use `--continue-from <verified-run-id>` to select an earlier successful delivery
from the same group when a newer task is unrelated. This option is mutually
exclusive with `--continue-latest`.

### Custom team JSON

```powershell
python -m src.cli.app create-scenario --config docs/examples/custom-team.json
```

Use the printed group and conversation IDs with `send --start-task`. The roster
has a name and 3–9 agents. Each agent specifies a unique lowercase `id`, a
`title`, a `prompt`, and a runtime `role`: `supervisor`, `researcher`, `coder`,
or `verifier`. Include one supervisor, at least one coder, and one final verifier.
The supervisor plans; the researcher analyzes evidence, the coder produces
files or uses explicitly granted tools, and the verifier independently checks
deliverables.

Optional `tools` narrows or selects permissions within the runtime role. A
coder needs `write_file`. With no tool list, coders receive basic file tools
and clarification; opt in to networking, Python execution or Git as needed.
A Python delivery requires the final verifier to have `run_python` (its default).
The verifier reads declared files through the existing isolated verification
workflow. File, network and Git policies and approvals still apply.
`--config` is an alternative to the course `--archive ... --scenario ...` form.


### Extracted course Markdown

Use `create-scenario --roles-file PATH` with an extracted
`01_role_initialization.md`. The CLI matches the roster to a course scenario
and preserves the role prompts. Optionally supply `--scenario` to check that
the file matches the intended team. Custom rosters with explicit runtime
roles and grants use `--config`.

To submit a task Markdown file through PowerShell, read it with
`$task = Get-Content -Raw -Encoding utf8 -LiteralPath "02_task_1.md"`
and use `send --start-task --text $task` with the group IDs.
