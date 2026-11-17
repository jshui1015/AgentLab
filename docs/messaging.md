# Agent注册表和消息路由

> 文档核对：2026-11-17。消息可见性以成员与显式接收者为准，工具权限在 ToolExecutor 执行时检查。自定义成员 ID 保留身份，不因映射为同一 role 而合并消息。
> 导航：[文档索引](README.md) · [当前架构](architecture.md) · [自定义团队](custom-teams.md) · [模型切换](llm-providers.md)。

`AgentRegistry`管理AgentProfile及人类身份，支持按能力查找Agent和查询工具许可。实际执行时由 ToolExecutor 结合成员工具集合、任务授权和运行时策略拦截；消息路由本身不执行工具。

`MessageRouter`创建会话并按显式接收者投递消息。示例：

```python
from src.orchestration.models import AgentProfile, Conversation, Message
from src.orchestration.registry import AgentRegistry
from src.orchestration.router import MessageRouter

registry = AgentRegistry()
registry.register_human()
registry.register(AgentProfile('coder', 'coder', ('coding',), ('read_file', 'write_file')))
router = MessageRouter(registry)
chat = router.create_conversation('human:user', Conversation(('human:user', 'coder'), kind='direct'))
router.send('human:user', Message(chat.id, 'human:user', ('coder',), '请编写脚本'))
messages = router.inbox('coder', chat.id)
router.send('coder', Message(chat.id, 'coder', ('human:user',), '已收到'))
```

群聊使用kind='group'及多个已注册成员。广播必须明确填写所有接收者；没有空接收者默认广播。history只显示自己发送或收到的消息，inbox只显示收到的消息，两者都不会消费消息。非会话成员无法读取历史或发送消息。重复消息id被拒绝，投递前完成全部接收者检查。

运行时必须提供可信actor_id，不得直接采用模型声称的身份。这里是单进程内存实现，没有登录认证、持久化、线程并发、动态成员变更或模型自动轮询；不可将此接口直接暴露成无认证网络服务。Graph 已为 Agent 绑定身份，从全部授权会话提取当前任务可见历史，持久化由检查点层负责。私聊不会自动复制到群聊，也不会自动把全部历史传给Supervisor。

测试：`python -m unittest discover -s tests -p test_messaging.py -v`。不调用模型或Docker。

## 运行级 CLI

新 Graph 已注册 `human:user`，创建人类群聊及四个私聊。应用层和 CLI 的成员隔离、检查点写锁和恢复投递见 [运行消息说明](run-messaging.md)。Router 本身仍是内存对象；运行消息的跨进程保存由 SQLite 检查点完成。
