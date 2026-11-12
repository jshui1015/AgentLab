# 人工请求与审批 CLI

统一入口现已提供 `requests`、`answer`、`approve`、`reject`，直接调用岗位 2 的 `HumanApprovalService`。这些命令只查询或保存决定，不执行工具，不自动恢复任务，也不调用 HKGAI。

## 使用

```bash
# 默认只列出 PENDING 请求
python -m src.cli.app requests --run-id <运行ID>

# 查看全部或指定状态
python -m src.cli.app requests --run-id <运行ID> --status ALL
python -m src.cli.app requests --run-id <运行ID> --status APPROVED

# 回复澄清请求
python -m src.cli.app answer --run-id <运行ID> --request-id <请求ID> --text "使用 Markdown"

# 批准或拒绝审批请求；两者均可记录原因
python -m src.cli.app approve --run-id <运行ID> --request-id <请求ID> --reason "已核对目标和参数"
python -m src.cli.app reject --run-id <运行ID> --request-id <请求ID> --reason "保留原文件"
```

运行 ID、请求 ID 均为 32 位小写十六进制字符串。请求列表展示类型、问题、子任务、Agent、执行轮次、状态，以及审批动作名称、参数和目标。查询没有匹配请求时正常返回 0；参数、运行、请求或数据库错误返回 2。

`answer` 只处理 clarification，`approve/reject` 只处理 approval。请求必须属于指定运行。重复提交相同回复/决定及原因会返回已有记录；不同回复、冲突决定或变化的原因由后端拒绝。

## 数据库约定

统一使用每次运行自己的数据库：

```text
runs/<运行ID>/
├── checkpoint.sqlite
├── approval.sqlite
└── graph.json
```

公共应用层位于 `src/application/human_requests.py`：

```python
list_requests(run_id, status="PENDING")  # status=None 表示全部
answer_request(run_id, request_id, answer)
decide_approval(run_id, request_id, decision, reason=None)
approval_database_path(run_id)
```

运行目录必须已经存在；查询没有审批库的旧运行返回空列表，不创建数据库。回复和决定在缺少审批库时明确报错。损坏数据库不会被自动修复或替换。

岗位 2 后续工具接入时使用同一路径：

```python
from src.application.human_requests import approval_database_path
from src.hitl.service import HumanApprovalService
from src.hitl.store import ApprovalStore

# run_id 为运行时已分配的总任务 ID，且 runs/<run_id>/ 已存在。
human = HumanApprovalService(ApprovalStore(approval_database_path(run_id)))
```

这是新统一约定；不会自动回退到岗位 2 历史示例的共享 `runs/approval.sqlite`，也不自动迁移共享库。执行上下文的 `task_id` 使用总运行 ID，子任务身份放在 `subtask_id`。

应用层拒绝越出运行目录的路径以及数据库、WAL、SHM、journal 的符号链接。它不提供多用户登录或身份认证；当前命令供可信的本地人类用户操作，不应直接暴露为无认证网络接口或允许模型调用审批命令。

## 查询只读与决定持久化

`ApprovalStore` 新增两个可选构造参数，默认行为保持原样：

- `read_only=True`：不初始化数据库。查询时复制稳定的数据库和 WAL 到临时目录，在副本上只读查询，因此不会在原运行目录创建 WAL/SHM。复制期间文件变化会有限重试，无法取得稳定快照时明确报错。
- `initialize=False`：打开已有数据库，不创建目录、数据库、表或修改 journal 模式。CLI 保存回复和决定采用此模式，继续使用原有事务、任务归属和幂等校验。

普通 `mode=ro` 仍可能为 WAL 库生成附属文件，因此查询使用临时快照。活跃 WAL 中已经提交的请求也包含在查询结果中；未提交事务不可见。

## 与 Graph 恢复的边界

保存决定后可以先查状态，再从已支持的安全边界恢复：

```bash
python -m src.cli.app status --run-id <运行ID>
python -m src.cli.app resume --run-id <运行ID>
```

**本次完成的是人工请求命令与服务适配，尚未接通 Graph 的审批暂停和动作级恢复。** 当前普通 Graph 运行不会自动产生这些请求；CLI 可处理工具后端按上述约定保存的真实请求。

后续需将 `ToolExecutor` 接入 Agent 循环，在 `WAITING_APPROVAL/WAITING_HUMAN` 保存请求、动作、上下文和持久工作区。恢复时使用原轮次和原审批 ID；拒绝、参数变化和 UNKNOWN 均按岗位 2 的规则处理，不得将任意 handler 中断直接标记为安全。

## 验证

```bash
python -m unittest discover -s tests -p test_human_requests.py -v
python -m unittest discover -s tests -v
```

专项测试使用真实 SQLite、HumanApprovalService 和 ToolExecutor。Git 操作用 Mock，不调用真实模型或远端仓库；覆盖查询无目录改动、活跃 WAL、请求归属、类型校验、幂等与冲突，以及批准命令不执行工具、后续工具网关只执行一次。
