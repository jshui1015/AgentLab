# 岗位 2：工具、沙箱与人工审批接口说明

> **归档说明（2026-11-18）：** 本文保留阶段交付时的原始范围和结果，不再随当前代码更新。现行说明见 [文档索引](../README.md)。

> 文档核对：2026-11-17。历史记录/阶段基线：保留原范围、测试数字与结论，不代表当前系统能力上限或最新验收。当前入口、动态团队、模型选择、安全与恢复规则以架构总览及对应专题为准。
> 导航：[文档索引](../README.md) · [当前架构](../architecture.md) · [自定义团队](../custom-teams.md) · [模型切换](../llm-providers.md)。

状态：11 月 13 日前的接口交付版本  
分支：`role2-tools-sandbox-hitl`

## 1. 当前交付范围

本版本交付：

- Agent 私有工作区和产物交接
- 文件读写、更新、删除
- Docker Python 执行
- 联网搜索和网页抓取
- Git commit 和 Git push
- 澄清与审批 SQLite 持久化
- 审批绑定动作参数和执行轮次
- 一次审批一次执行
- 恢复时 RUNNING 记录标记 UNKNOWN，禁止自动重跑
- 21 个岗位 2 专项测试
- 四场景契约演示和 JSON 证据

## 2. 是否需要主流程对接才能看完整效果

部分需要。

无需主流程对接即可验证：

```powershell
python scripts\role2_contract_demo.py C:\path\to\role2-contract-demo.json
```

该演示直接调用工具和审批接口，覆盖：

- `WAITING_APPROVAL`
- `REJECTED`
- `SUCCEEDED`
- 同一审批重复执行复用 `execution_id`
- 参数变化返回 `MISMATCH`

需要岗位 1 接入后才能验证：

- HKGAI 模型自主选择 `git_push`
- Graph 在 `WAITING_APPROVAL` 时保存并恢复检查点
- CLI 展示待审批请求并提交批准或拒绝
- 真实 HKGAI 任务中的暂停、恢复和最终验收

## 3. 岗位 1 调用接口

统一 CLI 已接入人工请求查询和决定保存，采用每运行 `runs/<运行ID>/approval.sqlite`。下方 `runs/approval.sqlite` 为历史共享库示例，后续联调请使用 `application.human_requests.approval_database_path(run_id)`；详见 [人工请求 CLI](../human-requests.md)。Graph 工具与审批等待现已接入，新增验证见 [Graph HITL](../graph-hitl.md)；下文测试数量和交接清单保留为岗位 2 交付时记录。

```python
from src.hitl.service import ExecutionContext, HumanApprovalService
from src.hitl.store import ApprovalStore
from src.tools.executor import ToolExecutor

human = HumanApprovalService(ApprovalStore("runs/approval.sqlite"))
executor = ToolExecutor(agent_work_dir, human)

context = ExecutionContext(
    task_id="task-id",
    agent_id="coder",
    subtask_id="subtask-id",
    attempt=1,
)

outcome = executor.execute_action(context, action, approval_id=None)
```

返回 `ExecutionOutcome`：

```text
execution_id
status
result
request_id
```

调用签名：

```python
ToolExecutor.execute_action(context, action, approval_id=None)
```

## 4. 状态与调度动作

| 状态 | 含义 | 岗位 1 应执行的动作 |
|---|---|---|
| SUCCEEDED | 工具成功 | 继续后续节点 |
| FAILED | 工具失败 | 记录失败并进入返工或失败处理 |
| WAITING_APPROVAL | 等待审批 | 设置任务 `WAITING_APPROVAL`，保存检查点 |
| REJECTED | 审批拒绝 | 不执行工具，向 Agent 返回拒绝原因 |
| MISMATCH | 参数、目标或轮次变化 | 重新申请审批 |
| UNKNOWN | 外部动作结果不确定 | 暂停并请求人工核查，禁止自动重跑 |

`WAITING_APPROVAL` 检查点至少保存：

```json
{
  "task_status": "WAITING_APPROVAL",
  "request_id": "审批请求 ID",
  "action": "git_push",
  "attempt": 1
}
```

恢复时调用：

```python
executor.execute_action(context, action, approval_id=saved_request_id)
```

## 5. 审批接口

```python
request = human.request_approval(context, action, question=None)
requests = human.list_requests(task_id, status="PENDING")
request = human.answer_request(task_id, request_id, answer)
request = human.decide_approval(task_id, request_id, "approve", reason=None)
request = human.decide_approval(task_id, request_id, "reject", reason="原因")
```

状态：

```text
澄清：PENDING -> ANSWERED
审批：PENDING -> APPROVED / REJECTED
执行：RUNNING -> SUCCEEDED / FAILED / UNKNOWN
```

重复提交相同决定返回已有结果；冲突决定报错。

## 6. 动作和权限

| 动作 | 必填参数 | 可选参数 | 审批 |
|---|---|---|---|
| read_file | path |  | 否 |
| write_file | path, content |  | 新建否，覆盖已有文件是 |
| update_file | path, content |  | 是 |
| delete_file | path |  | 是 |
| run_python | path |  | 否 |
| web_search | query | limit | 否 |
| fetch_url | url | max_chars | 否 |
| git_commit | message | paths | 是 |
| git_push |  | remote, branch | 是 |

所有动作参数值均为字符串。`paths` 可使用 JSON 字符串数组或逗号分隔字符串。

## 7. 安全边界

- 文件路径必须是工作区内相对路径，禁止 `../`、绝对路径和盘符路径。
- 文档类文件只允许 `.md`、`.txt`，代码只允许 `.py`。
- 暂存输入放在只读 `inputs/`，文件工具禁止修改或删除。
- 每个 Agent、子任务和 attempt 使用独立工作区。
- 产物发布记录 SHA-256 和生成轮次，可失效，不向下游共享整个私有目录。
- 覆盖/修改/删除已有文件、Git commit与push分别审批；当前实际目标绑定及验收见[运行时审批策略](../runtime-approval-policy.md)。
- 审批绑定 task、subtask、agent、attempt、动作名称和参数摘要。
- 参数改变后旧审批失效。
- 相同 approval 只允许一个 execution。
- 恢复发现旧 RUNNING 记录时标记 UNKNOWN，不自动重复外部动作。
- 网页抓取禁止 localhost、内网 IP 和 URL 内嵌凭据。

## 8. 测试和证据

专项测试：

```powershell
python -m unittest tests.test_file_tools tests.test_hitl tests.test_workspace tests.test_executor tests.test_web_git -v
```

结果：`21 tests OK`

全量测试：

```powershell
python -m unittest discover -s tests -v
```

结果：`115 tests OK`

四场景证据：

`docs/evidence/role2-contract-demo.json`

证据包含：

- request_id
- execution_id
- 四场景状态
- 远端引用变化
- 审批后的 execution 记录

## 9. 给岗位 4 的测试用例

- `tests/test_file_tools.py`：越权、扩展名、只读输入、更新和删除
- `tests/test_workspace.py`：工作区隔离、产物发布、失效和交接
- `tests/test_hitl.py`：审批持久化、参数绑定、拒绝和重复决定
- `tests/test_executor.py`：待审批、拒绝、参数变化、幂等和 UNKNOWN
- `tests/test_web_git.py`：内网拦截、搜索解析、真实本地 Git push

## 10. 尚未完成，属于 11 月 17 日联调范围

- 岗位 1 将 `ToolExecutor` 接入 CLI 和 Graph 调度器
- 动作解析器和 Agent 提示词加入新增工具
- 真实 HKGAI 触发审批流程
- CLI 展示待审批请求、批准、拒绝和恢复
- 保存真实运行截图和最终报告数据

## 11. 交接检查

- [x] 文件工具完成
- [x] 搜索和 Git 工具完成
- [x] 工作区与产物隔离完成
- [x] 审批 SQLite 持久化完成
- [x] 审批参数绑定完成
- [x] 一次审批一次执行完成
- [x] 21 个岗位 2 测试通过
- [x] 115 个全量测试通过
- [x] 四场景证据 JSON 已生成
- [ ] 岗位 1 CLI / Graph 接入
- [ ] 真实 HKGAI 端到端审批联调
