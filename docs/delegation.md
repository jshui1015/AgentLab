# 主动创建与委派子任务

> 文档核对：2026-11-17。主动委派复用同一调度器、预算和检查点；成员 ID 与执行角色分离，配置多个 coder 不表示每个成员必然获得任务。
> 导航：[文档索引](README.md) · [当前架构](architecture.md) · [自定义团队](custom-teams.md) · [模型切换](llm-providers.md)。

动态入口已支持协商动作：

```json
{"name":"delegate_task","arguments":{"goal":"分析输入文本格式，给出处理建议","capability":"researcher","acceptance_criteria":["明确格式","给出处理建议"]}}
```

运行：`python -m src.cli.graph --task tasks/word_count.json`，使用HKGAI并消耗API额度。模型是否选择委派取决于任务需要，不保证每次运行出现该动作。

调度器根据能力选择其他具备执行处理器的Agent，生成UUID子任务，绑定同一task_id、parent_subtask_id及depth+1。模型不能指定身份、状态或依赖。父节点进入WAITING_DEPENDENCY，子节点执行独立协商和处理器，完成后父节点恢复READY，在原协商循环的下一轮接收结果。不会重复发起父任务协商或重复运行已完成子任务。

当前是同步等待的嵌套调度，不是持久化暂停恢复。子任务继承父任务已经完成的前置依赖，不依赖父任务本身，因此不会引入父子循环。父执行器显式收到子结果；父结果的delegated_results递归携带证据，最终Verifier可沿原图依赖看到新增任务证据。

预算：全部子任务（含初始图）最多8，委派深度最多2，每父节点最多2个子任务，每节点最多4轮协商。配置由GraphScheduler和Negotiator构造参数控制。预算不足、未知能力或没有其他可用Agent时返回错误，父Agent可在剩余轮次内接受或拒绝。每次delegate_task消耗一轮协商，即使委派被拒绝。

子任务拒绝/失败会回传父Agent，允许其继续决策；失败子任务仍计入整体失败，不能被父节点成功掩盖。可恢复的委派失败尚无独立评分策略。子任务失败不强制取消父节点，原图依赖失败仍正常取消下游。

Researcher 只分析提供给它的上下文。新计划中的 Coder 节点按声明的文件合同工作。协商委派动作当前只携带目标、能力和验收条件，适用于 Researcher 建议，尚未扩展为动态文件生产合同。新动作只在graph入口协商阶段启用，不改变team或单Agent入口。
