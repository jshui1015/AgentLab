# AgentLab 联调接口规范 v1

> **归档说明（2026-11-18）：** 本文保留阶段交付时的原始范围和结果，不再随当前代码更新。现行说明见 [文档索引](../README.md)。

> 文档核对：2026-11-17。历史记录/阶段基线：保留原范围、测试数字与结论，不代表当前系统能力上限或最新验收。当前入口、动态团队、模型选择、安全与恢复规则以架构总览及对应专题为准。
> 导航：[文档索引](../README.md) · [当前架构](../architecture.md) · [自定义团队](../custom-teams.md) · [模型切换](../llm-providers.md)。

本文是岗位 1、2、3、4 的实现与联调基线。接口签名和新增字段为约定，现有实现以仓库代码为准。沿用 `HumanRequest`、`RunEvent`、`ToolResult` 和 `graph --resume`。

## 1. 澄清、审批与恢复

| 接口 | 输入和行为 | 负责人 |
| --- | --- | --- |
| `list_requests(task_id, status="PENDING")` | 列出用户有权处理的请求，返回请求 ID、子任务 ID、类型、问题和状态。审批请求同时展示拟执行的动作及参数。 | 岗位 2 提供，岗位 1 接 CLI |
| `answer_request(task_id, request_id, answer)` | 保存非空回复，请求从 `PENDING` 转为 `ANSWERED`。恢复时向提出问题的 Agent 投递回复。 | 岗位 2 保存，岗位 1 投递 |
| `decide_approval(task_id, request_id, decision, reason=None)` | 决定为 `approve` 或 `reject`，请求转为 `APPROVED` 或 `REJECTED`。拒绝原因随恢复交给 Agent。 | 岗位 2 校验并保存，岗位 1 接 CLI |
| `graph --resume <运行ID>` | 从 SQLite 读取检查点。请求仍待处理时展示请求并保持等待。决定已保存时从对应节点和动作边界继续，跳过已完成节点。执行结果不确定时提示人工核查。 | 岗位 1 |

澄清等待用 `WAITING_HUMAN`，审批等待用 `WAITING_APPROVAL`。顺序调度在等待时保存检查点并交还 CLI。回复或审批只保存决定，由 `--resume` 继续。重复提交相同决定返回已有结果，冲突决定报错。

## 2. 工作区与产物权限

| 接口 | 输入和行为 |
| --- | --- |
| `open_workspace(task_id, subtask_id, attempt, actor_id)` | 每次执行分配独立目录。身份由调度器绑定。Agent 可在自己的目录写临时文件和声明产物。 |
| `stage_inputs(workspace, input_refs)` | 只交接节点声明的原始输入和直接依赖的有效产物，按只读材料提供。容器挂载范围限于当前工作区，文件工具校验相对路径和解析后的真实路径。 |
| `publish_artifacts(workspace, output_paths)` | 节点验收通过后发布声明产物，记录产物 ID、生产节点、轮次、相对路径和内容摘要。下游按产物 ID 获得副本。 |

返工使用新的工作区。旧产物保留审计记录，并从有效交接清单移除。岗位 1 决定产物版本的有效性，岗位 2 落实隔离、只读和访问校验。

## 3. 审批状态与工具执行

审批请求状态为 `PENDING → APPROVED / REJECTED`，澄清为 `PENDING → ANSWERED`。动作执行状态单独记录。

| 接口 | 输入和行为 |
| --- | --- |
| `request_approval(context, action)` | 保存动作参数快照与摘要，返回 `request_id`。绑定任务、子任务、执行轮次、Agent 和实际操作目标。 |
| `execute_action(context, action, approval_id=None)` | 先校验身份、工具权限和工作区，再按需核对批准记录及动作摘要。参数、目标或轮次改变时重新申请。返回 `execution_id` 和 `ToolResult`。 |
| `get_execution(execution_id)` | 查询 `RUNNING`、`SUCCEEDED`、`FAILED` 或 `UNKNOWN` 及已知结果。恢复复用已记录结果。外部动作可能已发生且结果未保存时标为 `UNKNOWN`，等待核查。 |

每个批准只对应一次动作执行。岗位 2 在调用工具前持久化执行记录并登记批准的消费，岗位 1 负责展示、保存等待位置和恢复调度。

## 4. Agent 记忆读写

| 接口 | 输入和行为 |
| --- | --- |
| `retrieve_memory(actor_id, role, query, limit=3)` | 子任务执行前，由运行时传入 Agent 身份，以目标和验收条件检索。默认只查该 Agent 的经验，返回记忆 ID、摘要和来源任务 ID。 |
| `record_experience(actor_id, experience)` | 最终验收或任务终止后写入任务 ID、子任务 ID、轮次、结果、反馈摘要和可复用经验。区分已验收成功做法与失败教训。 |
| `memory_mode=on / off` | `off` 跳过读写。对照实验记录初始记忆版本，隔离实验运行的写入。 |

写入按 `(actor_id, task_id, subtask_id, attempt)` 去重。记忆保存经过筛选的经验和引用，密钥、私聊正文和审批参数留在各自受限记录中。岗位 3 实现记忆模块，岗位 1 集成读写，岗位 4 使用事件核对实验。

## 5. 事件协议

沿用 `RunEvent` 的 `id`、`task_id`、`subtask_id`、`actor_id`、`event_type`、`created_at`、`schema_version`、`data`，增加运行内单调递增的 `seq`。时间戳用 UTC，恢复后继续编号，评测按 `(task_id, id)` 去重。事件与对应状态一起持久化。

| 事件 | `data` 最少记录 |
| --- | --- |
| `task.started`、`task.finished` | 结束事件含 `status` |
| `subtask.attempt.started`、`subtask.attempt.finished` | `attempt`，结束事件另含 `status` 和 `elapsed_seconds` |
| `human.requested`、`human.resolved` | `request_id`、`kind`、`status` |
| `run.resumed` | 检查点位置 |
| `revision.started` | `revision_no` 和受影响的子任务 ID |
| `artifact.published`、`artifact.invalidated` | 产物 ID、路径和轮次 |
| `memory.retrieved`、`memory.recorded` | 记忆 ID、数量和模式 |

评测事件只记录必要状态和引用。澄清正文、私聊和敏感动作参数通过各自的权限接口读取。

## 6. 指标口径

| 指标 | 计算规则 |
| --- | --- |
| 任务完成率 | 成功任务数除以已终止任务数。分母含成功、失败和取消，等待中的运行单列。 |
| 子任务完成率 | 最终成功子任务数除以已终止子任务数，包含动态委派。同一子任务按最终状态计一次，返工轮次不重复计入。 |
| 任务总耗时 | 首次启动至终态的墙钟时间，包含人工等待和进程停止间隔。 |
| 活跃执行耗时 | 跨进程累加实际处理任务的时间，排除人工等待和停机。子任务活跃耗时累加各次执行尝试，含返工。 |
| 返工次数 | 每轮正式开始的返工计一次，同轮重跑多个节点仍计一次。 |

报告同时给出分子和分母，分母为零显示 `N/A`。现有 `graph.json.elapsed` 为单次进程耗时，跨恢复统计由岗位 1 接入，岗位 4 消费结果。

## 7. 联调用例

1. Coder 读取上游有效产物，发起 Git push 审批。用户通过 CLI 批准并恢复，运行时校验并执行一次。Verifier 完成验收后，将经验写入对应 Agent 的记忆。
2. 重跑拒绝分支，检查工具未执行，Agent 收到拒绝结果。
3. 触发一次返工，检查下游只收到新产物，旧产物记录失效，整轮返工计一次。
4. 在人工等待点重启，检查请求和执行记录可恢复，已完成动作及事件不重复。

正式测试集和通过标准在联调试跑后定稿。
