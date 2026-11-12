# 动态任务图

运行 `python -m src.cli.graph --task tasks/python_heap.json --max-revisions 1`。使用 HKGAI、Docker 和本地 .env。

Supervisor 生成最多 8 个节点。每项声明 id、goal、capability、dependencies、inputs、outputs 和 acceptance_criteria。新计划要求至少一个 Coder 和唯一最终 Verifier。每个输出有唯一 Coder 生产者。文件输入来自原始任务或直接依赖的有效产物，最终 Verifier 直接依赖所有最终产物的生产节点，并覆盖图中的其他节点。计划校验通过后才执行。

节点按依赖顺序协商和执行。Coder 使用独立持久目录，只交付本节点输出。节点通过局部验收后，产物写入可检查点保存的结果，下游据此获取输入。最终 Verifier 汇总验收，通过后发布交付物。Researcher 分析已提供的输入。

失败会取消依赖它的下游节点，独立分支继续。最终验收明确失败可触发有限返工，受影响的结果失效。运行目录保留 graph.json 和 checkpoint.sqlite，可用 `--resume <运行ID>` 从安全边界继续。

参考 [协商](negotiation.md)、[委派](delegation.md)、[验收](agent-verification.md)、[返工](graph-revision.md) 和 [恢复](checkpoints.md)。[联调接口规范](AgentLab_联调接口规范_v1.md) 定义各模块接入约定。工具执行和审批主链路已接入，见 [Graph HITL](graph-hitl.md)；记忆及累计指标仍待完善。
