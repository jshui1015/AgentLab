# Agent registry and message routing

> English counterpart of [the source document](messaging.md). Documentation review: 2026-11-18. This translation follows the current source document; implementation, regression results, real acceptance and merge status are separate claims.
> Navigation: [Index](../docs/README.md) · [Architecture](architecture.md) · [Custom teams](custom-teams.md) · [Providers](llm-providers.md).

Visibility follows membership and explicit recipients. ToolExecutor checks permissions at execution; members sharing a runtime role retain distinct messages and identities.

AgentRegistry manages AgentProfile and human identities, capability lookup and tool grants. ToolExecutor enforces grants together with task authorization and runtime policy; the router does not execute tools.

MessageRouter creates conversations and delivers to explicit recipients:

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

Groups use kind='group' with registered members. Broadcast requires listing every target; an empty recipient list is not broadcast. history returns sent/received messages; inbox returns received messages. Neither consumes them. Non-members cannot send/read. Duplicate message IDs are rejected and all recipients are checked before delivery.

The runtime supplies trusted actor_id rather than accepting a model-claimed identity. The router itself is an in-memory implementation, not authentication, durable storage, concurrent membership administration or automatic model polling. Do not expose it directly as an unauthenticated service. Graph binds identities, collects current-task visible history across authorized conversations and persists snapshots. Private messages are not copied into groups or automatically exposed to Supervisor.

Test: `python -m unittest discover -s tests -p test_messaging.py -v`; no model/Docker calls.

## Run-level CLI

Default Graph registers human:user and creates one human group plus four direct chats; custom teams follow their actual roster. See [run messaging](run-messaging.md) for isolation, checkpoint locks and delivery on resume. Cross-process storage belongs to SQLite checkpoints, not the in-memory router.
