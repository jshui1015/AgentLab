# 通用 Agent 验收

> 文档核对：2026-11-18。验收按成员的 verifier 角色选择独立处理器，使用授权输入与交付物；不能以群聊发言或模型自述替代实际测试结果。
> 导航：[文档索引](README.md) · [当前架构](architecture.md) · [自定义团队](custom-teams.md) · [模型切换](llm-providers.md)。

动态入口 `python -m src.cli.graph` 现在使用独立 Verifier 工具循环，不再强制调用任务专用硬规则。此说明取代归档的 `archive/role1-handoff.md` 中关于动态入口验收的早期描述。

Coder 的 finish 只检查声明产物存在、可读且非空，不代表最终验收通过。Verifier 独立审查原目标、交付物和依赖证据，编写测试并在 Docker 的只读执行快照上执行；只可写入/执行 verification_tests/ 下的 Python 测试，不可通过文件工具修改原始交付物。副本仅包含声明输入与输出，因此所有运行依赖必须声明为交付物。

声明输出含 .py 时，必须实际执行独立测试，且最近测试成功才能通过；测试修改后必须重跑。文档任务可直接审查。有效拒绝触发现有有限返工；格式错误可在16步预算内修正，预算耗尽为执行失败，不伪装成成果验收失败。verification_events 保存工具参数、生成测试内容、真实输出与错误，写入图节点结果；跨进程验证工作区保留，Docker执行副本使用后删除。

这不能证明模型测试完整、复杂度正确或结论绝对可靠。独立固定评测仍有必要。容器内代码、输入和产物只读；测试需写临时文件时使用 /tmp。Coder与Verifier执行均须审批，见[执行快照审批](python-execution-approval.md)。

新增通用任务配置使用 `"validator": "agent"`，输出允许 .py/.md/.txt；无需为每个算法增加运行时验证函数。旧专用验证器保留供单Agent、固定team入口及历史集成测试使用，这些入口尚未迁移；旧六类集成报告与新版最小堆运行对应不同版本。

```powershell
conda activate agentlab
cd D:\hkust\NLP\agentlab
python -m unittest discover -s tests -v
python -m src.cli.graph --task tasks/python_heap.json --max-revisions 1
```

堆任务要求 MinHeap(iterable=())、push/pop/peek/len、重复值/负数和空堆异常，交付 heap.py、test_heap.py、README.md。真实运行会调用HKGAI并消耗额度。

以下为历史真实证据，不是当前全量回归结论：真实 HKGAI 最小堆运行 `bb28c0fc7fa447ed9ba0fc147dd81cab` 的 5 个节点全部成功，三个 Coder 分别交付实现、测试和文档。最终 Verifier 通过 7 项测试及补充边界检查。该次未触发返工。


## Booking dashboard behavior check

Set `"behavior_check": "booking_dashboard"` on a task JSON that declares
`dashboard.py` as an output and uses the agent validator. This opt-in check
runs after the final verifier passes and before Graph publishes its outputs.
It requires the local Docker images `python:3.13-slim` and `node:26-slim`.
The dashboard must accept `--records PATH` and emit self-contained HTML on
stdout. The behavior check uses the course dashboard IDs (`start-date`,
`end-date`, `apply-filter`, `reset-filter`, `room-summary`, `cancellations`,
and the four chart containers `booking-bars`, `minute-bars`, `day-bars`,
`hour-bars`).

The check triggers the page's Apply and Reset handlers against a synthetic
booking fixture in an isolated DOM harness. It asserts room counts and
durations, busiest days and hours, and cancellation totals. Graph saves the
result under the final node's `behavior_check` and blocks publishing if the
check fails. Browser rendering and accessibility can be checked separately.
