# 最小三Agent协作

> **归档说明（2026-11-18）：** 本文保留阶段交付时的原始范围和结果，不再随当前代码更新。现行说明见 [文档索引](../README.md)。

> 文档核对：2026-11-17。历史记录/阶段基线：保留原范围、测试数字与结论，不代表当前系统能力上限或最新验收。当前入口、动态团队、模型选择、安全与恢复规则以架构总览及对应专题为准。
> 导航：[文档索引](../README.md) · [当前架构](../architecture.md) · [自定义团队](../custom-teams.md) · [模型切换](../llm-providers.md)。

从项目根目录运行（需Docker）：

```powershell
python -m src.cli.team --agent json-mock --task tasks/beijing_time.json
python -m src.cli.team --agent hkgai --task tasks/beijing_time.json
```

json-mock离线验证数据流；hkgai使用本地.env，分别创建Supervisor、Coder、Verifier模型客户端和独立上下文。Supervisor生成两个阶段目标，Coder复用现有受限工具循环，Verifier接收声明的输出产物并独立验收。硬规则失败不会被模型验收覆盖。任务目标始终包含原始要求。

模型仅接收绑定身份可见的消息，发送身份由运行时固定。最终collaboration.json记录子任务、依赖、状态、耗时、验收和Supervisor可见消息；原有run.json是Coder执行记录，不能用它替代整体协作状态。

当前是固定角色、顺序执行的最小协作链路：模型动态生成阶段目标，不是任意任务图调度。默认最多两次执行尝试，每次最多六个动作（含失败动作）；工具错误和硬规则验收失败反馈给Coder继续修改。Verifier拒绝时，Supervisor通过消息转发意见，Coder保留上下文修改并重新执行，再独立验收。每次尝试都必须有本次成功执行Python记录，旧记录不能直接用于finish。

collaboration.json的attempts保留各轮执行和验收证据；subtasks包含attempt_count和max_attempts。耗尽预算后整体FAILED。协议/API错误终止任务，不自动重复网络调用。原单Agent入口仍默认工具失败即停止。

尚未实现模型任意发消息/主动委派、并发、HITL、持久化恢复及每Agent私有沙箱；产物交接仍由运行时读取当前任务工作区。每次运行使用新的Collaboration实例。
