# 动态任务图

> 文档核对：2026-11-18。默认四角色只是默认团队。自定义团队按成员注册并走模型规划；人数与节点数、并行上限不同。当前限制见自定义团队说明。
> 导航：[文档索引](README.md) · [当前架构](architecture.md) · [自定义团队](custom-teams.md) · [模型切换](llm-providers.md)。

运行 `python -m src.cli.graph --task tasks/python_heap.json --max-revisions 1`。按 LLM_PROVIDER 使用 HKGAI 或 DeepSeek、Docker 和本地 .env。

当前规划提示要求 Supervisor 生成最多 8 个子任务；这是提示预算，不是团队固定人数。每项声明 id、goal、capability、dependencies、inputs、outputs 和 acceptance_criteria。新计划要求至少一个 Coder 和唯一最终 Verifier。每个输出有唯一 Coder 生产者。文件输入来自原始任务或直接依赖的有效产物，最终 Verifier 直接依赖所有最终产物的生产节点，并覆盖图中的其他节点。计划校验通过后才执行。

节点按依赖顺序协商和执行。Coder 使用独立持久目录，只交付本节点输出。节点通过局部验收后，产物写入可检查点保存的结果，下游据此获取输入。最终 Verifier 汇总验收，通过后发布交付物。Researcher 分析已提供的输入。

失败会取消依赖它的下游节点，独立分支继续。最终验收明确失败可触发有限返工，受影响的结果失效。运行目录保留 graph.json 和 checkpoint.sqlite，可用 `--resume <运行ID>` 从安全边界继续。

参考 [协商](negotiation.md)、[委派](delegation.md)、[验收](agent-verification.md)、[返工](graph-revision.md) 和 [恢复](checkpoints.md)。[联调接口规范 v1](archive/AgentLab_联调接口规范_v1.md) 仅保留为历史接入基线。工具执行和审批主链路已接入，见 [Graph HITL](graph-hitl.md)；跨恢复累计指标已接入；记忆已有 Graph 适配层，后端联调与对照评测仍待完成。
