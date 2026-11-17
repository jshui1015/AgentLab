# 委派授权策略

> 文档核对：2026-11-18。身份可以自定义，但执行角色和委派能力受运行时配置限制；岗位 prompt 不能添加工具或扩大可委派范围。
> 导航：[文档索引](README.md) · [当前架构](architecture.md) · [自定义团队](custom-teams.md) · [模型切换](llm-providers.md)。

GraphScheduler在创建子任务前执行DelegationPolicy：发送Agent必须在allowed_tools中显式获得delegate_task；请求能力必须属于接收Agent；发送角色、请求能力、接收角色必须匹配授权三元组。模型不能修改授权。未声明的组合默认拒绝；同时要求接收Agent存在执行处理器且不是自己。

默认规则：Coder → Researcher（researcher能力），Verifier → Researcher；Supervisor → Researcher/Coder/Verifier。Researcher不获委派权限，禁止通过向Coder委派扩大执行能力。可由可信运行时代码传入DelegationPolicy规则集；空集合表示全部拒绝。

权限通过后仍检查总数量、父任务委派次数和深度预算；所有检查通过才生成子任务。拒绝返回父Agent作为下一轮协商反馈，不创建子任务，不执行接收者处理器；父Agent可以接受原任务继续执行。

graph.json的events包含delegation.denied和delegation.authorized，记录发送者、请求能力、接收者（获准时）和子任务ID。此策略授权的是协商阶段创建任务，不能替代具体工具执行的权限检查或HITL审批。

动态CLI已显式授予Coder、Verifier、Supervisor的delegate_task权限。现有注册工具权限查询仍需各执行器分别接入。运行：`python -m src.cli.graph --task tasks/word_count.json`。
