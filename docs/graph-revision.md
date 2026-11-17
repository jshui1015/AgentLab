# 动态入口有限返工

> 文档核对：2026-11-17。revisions 是整图返工轮数，不等于重跑节点数。审批/澄清恢复不是返工；完成后重复恢复不得改写终态指标。
> 导航：[文档索引](README.md) · [当前架构](architecture.md) · [自定义团队](custom-teams.md) · [模型切换](llm-providers.md)。

`python -m src.cli.graph --task tasks/word_count.json --max-revisions 1`

默认最多一次返工（首次执行+一次重跑）。--max-revisions允许0至3，是整张图的共享预算，不是每个Verifier各自的预算。每节点max_attempts随该预算设定；协商被拒绝不会增加执行次数，但重开协商仍受总返工次数限制。

仅注册角色为verifier的节点返回success=false且revision_required=true时触发。CLI仅在明确验收失败或缺失产物时设置该标记；网络、格式和执行器异常不会被当作验收失败自动重试。非Verifier不能靠返回该字段触发上游重跑。

运行时从失败Verifier的上游图中定位Coder，不接受模型指定任意返工ID。对相关Coder、全部传递下游、受影响父子委派任务清除当前results，记录NEEDS_REVISION与result.invalidated，再排入PENDING。独立分支与未受影响的前置分析保留。重跑时通过__revision__传入失败反馈，并重新协商。相关子任务结果递归重新生成，旧结果仅保留在invalidated_results审计历史，不作为当前依赖输入。

当前为保守策略：多个上游Coder全部重跑，未做精确归因。委派子节点在父节点执行前重新生成；不重复创建已有子节点，但模型仍可在剩余全局预算内新建委派。候选任务列表和权限、深度限制保持有效。

验收未通过且预算耗尽时FAILED，events记录revision.exhausted。graph.json包含revision_count、invalidated_results及每节点累计attempt_count。新版 Coder 子任务工作区为按 attempt 分配的持久目录，各轮执行结果可在 graph.json 当前结果与失效历史中查看。

新版图按各节点的输入、输出和验收条件执行。下游从当前依赖结果取得产物，缺失即报错。旧产物结果只供审计。进程退出后的恢复边界见 [检查点](checkpoints.md)。
