# 公共数据协议 v1.0

> 文档核对：2026-11-17。此页保留初始协议背景；当前路由、调度、审批和隔离已实现。模型字段与检查点兼容规则以代码和具体接口文档为准。
> 导航：[文档索引](README.md) · [当前架构](architecture.md) · [自定义团队](custom-teams.md) · [模型切换](llm-providers.md)。

本协议为四人并行开发的接口基线。统一从 `src.orchestration.models` 导入；使用 Python 标准库 dataclass，无新增依赖。本文保留最初的数据结构基线；路由、调度、审批和隔离已有实现，当前字段以代码及当前架构说明为准。

## 数据结构与负责人

| 结构 | 含义与关键字段 | 主接入岗位 |
| --- | --- | --- |
| Task | 总任务：id、goal、workspace、输入输出、validator、status、conversation_id | 1、4 |
| SubTask | 子任务：task_id、assigned_agent_id、dependencies、acceptance_criteria、attempt_count、max_attempts、delegation_depth | 1 |
| AgentProfile | 身份、role、capabilities、allowed_tools | 1、2、3 |
| Conversation | direct/group、member_ids | 1、4 |
| Message | conversation_id、sender_id、recipient_ids、content、kind、任务引用和artifact_ids | 1、4 |
| Action / ToolResult | 沿用现有动作和执行结果接口 | 2 |
| Artifact | task_id、owner_agent_id、relative_path、subtask_id | 2、3 |
| VerificationResult | passed、feedback、可选score、证据artifact引用 | 3、4 |
| HumanRequest | clarification/approval、question、具体action、status、response | 2、4 |
| RunEvent | task_id、actor_id、event_type、data、created_at、schema_version | 全员 |

## 标识、时间与序列化

- 自动生成的id为UUID十六进制字符串；Agent和人类身份由注册表统一提供，人类推荐使用 `human:user`。所有引用字段使用id，不使用显示名称。
- created_at统一为带UTC偏移的ISO 8601字符串；展示层可转北京时间。耗时使用单调时钟计算秒数，不用墙上时间相减。
- 使用 `to_record(instance)` 转为JSON可序列化字典：Path转字符串、tuple转数组、枚举转值。此函数不负责反序列化或校验外部模型输出；接入处必须校验。
- Task、Action、ToolResult保留原有构造参数与返回格式，现有CLI继续运行。Task.status保留字符串兼容，新增代码使用TaskStatus常量。

## 状态与调度约定

推荐状态流：PENDING → READY → RUNNING → SUCCEEDED/FAILED；等待人类进入WAITING_HUMAN或WAITING_APPROVAL，恢复至RUNNING；验收失败进入NEEDS_REVISION，预算允许时重跑，否则FAILED；人工取消进入CANCELLED。

状态转换由岗位1调度器执行，数据类本身不执行状态机。dependencies引用同一总任务内的SubTask.id，不是执行顺序编号；调度器必须检查缺失依赖、自依赖、循环依赖和依赖失败。parent_subtask_id仅表示委派来源，不自动形成执行依赖。attempt_count从0开始，每次开始执行加1；max_attempts包含首次执行，默认2；delegation_depth从0开始，上限由运行配置提供。

## 会话与交接约定

- direct恰好两名成员，group至少两名成员，成员不能重复。
- Message.recipient_ids必须显式指定接收人；不使用空列表表示广播。群发时填全体目标成员。
- 路由器必须校验发送人与接收人属于会话，并仅向目标成员投递。数据类不提供访问授权。
- kind建议使用text、delegate、accept、reject、help、result；消息不会自动改变任务负责人，需调度器确认。
- Artifact.relative_path只能是拥有者私有工作区内的相对路径。岗位2校验路径、接收者权限并复制成果；传递artifact id不等于获准访问原文件。文档产物仅.md/.txt，代码产物可.py。

## 审批与验收约定

- HumanRequest为clarification时可不含action；approval必须携带具体Action。status为PENDING、ANSWERED、APPROVED或REJECTED。
- frozen数据类不递归冻结内部字典。岗位2持久化审批时必须保存动作参数快照并绑定摘要，执行前再次比对；不能仅凭request id放行修改后的参数。回复时生成更新后的记录，不原地修改action.arguments。
- VerificationResult.score可省略，填写时为0到1；passed是验收结论，feedback说明证据、缺陷或修改建议。总任务的subtask_id为空，子任务验收必须填写。硬规则失败不能被LLM高分覆盖。
- 当前Action仍仅支持原有四类工具动作；新增工具需同时更新动作解析器、执行分派和权限检查。

## 事件约定

event_type建议为task.created、subtask.assigned、message.sent、tool.completed、human.requested、human.resolved、verification.completed、memory.retrieved、task.completed。data保存该事件所需的JSON数据，不包含密钥；使用同一task_id串联子任务、工具、审批、记忆与评测。schema_version为1.0。

## 下一步接入

岗位1实现注册、任务图和消息路由；岗位2实现工作区及审批执行约束；岗位3以agent id隔离记忆并返回VerificationResult；岗位4消费RunEvent展示并统计。字段变更先更新本文和兼容性测试，再同步其他成员。
