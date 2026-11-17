# 运行时审批策略：已有文件变更与Git提交

> 文档核对：2026-11-18。文件新建与覆盖分开判断；write_file 覆盖也审批，git_commit 与 git_push 分别审批。Python 与一次性 fetch_url 由各自策略补充。
> 导航：[文档索引](README.md) · [当前架构](architecture.md) · [自定义团队](custom-teams.md) · [模型切换](llm-providers.md)。

本轮落实首批范围：Coder生产工作区内的覆盖/修改/删除和Git commit。复用既有WAITING_APPROVAL、requests、approve/reject及resume，不新增CLI命令。Python执行审批现已覆盖Coder和两种Verifier，详见[Python执行快照审批](python-execution-approval.md)。首版单次额外权限申请已支持按任务限制 fetch_url，见[一次性权限](one-action-permissions.md)；其他额外权限尚未开放。

## 执行入口

`src/tools/approval_policy.py` 在ToolExecutor分派前解析实际目标，返回直接执行/需要审批，或在越权、不支持、无效目标时拒绝。动作解析器只接受原有参数，模型不能提供runtime_binding、审批ID、身份或轮次。

| 动作 | 决策 | 审批绑定 |
| --- | --- | --- |
| write_file新建 | 直接执行 | 无人工请求 |
| write_file覆盖已有目标 | 等待审批 | 工作区、解析后的实际目标、原始参数、旧内容SHA-256、新内容SHA-256 |
| update_file修改已有目标 | 等待审批 | 同覆盖策略 |
| delete_file删除已有目标 | 等待审批 | 工作区、实际目标、旧内容SHA-256 |
| git_commit | 实际提交前等待审批 | 工作区、实际Git目录、HEAD、暂存索引摘要、拟提交文件内容摘要与模式、提交说明 |
| git_push | 保留原审批 | Graph继续绑定实际远端、引用和commit SHA；与commit分别批准 |

路径越界、只读输入修改、未授予工具、文件类型不支持，在创建人工请求前拒绝，不能通过批准提升权限。Git提交必须来自当前独立工作区，拒绝父仓库回退和经过符号链接的提交路径。不存在的删除/更新目标、没有可提交目标等无效动作直接失败，不能靠审批变成有效动作。

检查Git commit提案时只读查询，不提前git add或修改索引/历史。paths为空时绑定实际暂存区；指定paths时绑定指定普通文件。恢复后重新解析并核对目标，分派前再次检查；不一致返回MISMATCH，由既有工具循环为当前提案创建新请求，旧批准不能使用。覆盖目标被删除时，也会生成新的内容/目标绑定供重新审批。

本版本没有提供跨外部编辑器的文件锁或Git事务锁来阻止不合作的并发修改；核对后到实际写入/提交仍存在竞争窗口，不能据此宣称已解决任意恶意并发写入。审批窗口内的外部更改、文件模式更改和索引更改均有拒绝或重审批回归覆盖。

## 一次性与恢复

审批完成的实际执行记录仍按request_id幂等。成功的覆盖/删除/提交会改变自己的目标摘要；同一批准再次调用时返回原执行记录，避免误判自身变化而重复操作。RUNNING记录返回UNKNOWN并停止，不能猜测执行成功后重跑。新动作或新轮次必须重新评估。

批准和拒绝仍只写原approval.sqlite。Graph恢复、轮次、run_events和耗时按原规则保存。局部与最终Verifier收到由后端核实的human_approvals（请求ID、动作、状态、resolved_at），与需求澄清分开；不能把“没有需求提问”误判为“没有审批”。不把动作内容或敏感参数复制到运行事件。

## 验证

确定性回归：`python -m unittest tests.test_runtime_approval_policy -v`。包括三种文件动作的拒绝/批准/过期、Git提交拒绝时不改索引历史、批准后一次提交、目标/索引/模式变化、符号链接与未授权工具拒绝。跨进程Git测试已分别批准commit和push。

真实模型验收：`python scripts/real_runtime_approval_acceptance.py`。默认重新运行全部六条；`--category commit`只测提交，`--continue`明确选择跳过已有成功场景继续未完成验收。使用真实HKGAI、Graph、CLI、SQLite及独立本地Git，无外部GitHub写入。模型超时会失败退出并保留现场，不自动绕过审批，也不回退模拟模型。

原始证据见[real-runtime-approval-policy.json](evidence/real-runtime-approval-policy.json)。脚本验证拒绝后目标/历史不变、批准后原审批重复调用返回同一execution_id且不重复提交、目标变更后先WAITING_APPROVAL再批准执行。之前一个实际验收暴露Verifier缺少审批事实（34340bc46a6b48e1abaaeda45dd1c7c5），修正后已重新验收；其他模型连接失败现场不冒充通过。

## 本次结果

- 该版本的确定性回归通过；具体数量不作为当前提交的最新统计。
- 真实HKGAI六条场景均SUCCEEDED：覆盖reject/approve/stale分别为ee1fd1d2dc534f349aa4c36b80400c0d、7ccfa56961764b4bb2be4aa26d0d2783、d7d00f69ee3b4de0832f86c5bcb68136；commit三条最终复测分别为337129fb5a4f4830bd3e4c73659dc21d、1effb093940c4eaaa72ecb8f61339e0f、512f27e4dde54e4994eb757645e991f2。
- 审批库逐请求核对：reject敏感执行记录0条；approve记录1条；stale旧批准记录0条，新批准记录1条。记录含实际绑定内容及摘要。
- 升级后的commit→push兼容性另用真实HKGAI复测：先批准commit，再approve或reject push，两条均SUCCEEDED，分别fd8bbe09b51749cf84350b43968c5193、75f90c722f2f44d29b51f4ba14d5f1cb。各有2条请求与2条解决事件；完成后恢复仍不改变终态指标。证据见[两阶段Git指标](evidence/real-git-approval-metrics-policy-v2.json)。此前岗位4接收的旧单push审批证据保留不覆盖。
