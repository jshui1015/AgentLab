"""In-memory routing. Caller identities must come from the trusted runtime."""
from dataclasses import replace

from src.orchestration.models import Conversation, Message
from src.orchestration.registry import AgentRegistry


class MessageRouter:
    def __init__(self, registry: AgentRegistry):
        self._registry = registry
        self._conversations = {}
        self._messages = {}

    def create_conversation(self, actor_id: str, conversation: Conversation) -> Conversation:
        members = tuple(conversation.member_ids)
        snapshot = replace(conversation, member_ids=members)
        if actor_id not in members:
            raise ValueError("创建者必须属于会话")
        if not all(self._registry.contains(member) for member in members):
            raise ValueError("会话包含未注册身份")
        if snapshot.id in self._conversations:
            raise ValueError("会话已经存在")
        self._conversations[snapshot.id] = snapshot
        self._messages[snapshot.id] = []
        return snapshot

    def conversations(self, actor_id: str) -> tuple[Conversation, ...]:
        if not self._registry.contains(actor_id):
            raise ValueError("身份未注册")
        return tuple(conversation for conversation in self._conversations.values()
                     if actor_id in conversation.member_ids)

    def _conversation_for(self, actor_id, conversation_id):
        conversation = self._conversations.get(conversation_id)
        if conversation is None or actor_id not in conversation.member_ids:
            raise ValueError("会话不存在或无权访问")
        return conversation

    def send(self, actor_id: str, message: Message) -> Message:
        conversation = self._conversation_for(actor_id, message.conversation_id)
        if message.sender_id != actor_id:
            raise ValueError("不能冒充其他发送者")
        recipients = tuple(message.recipient_ids)
        if not recipients or len(set(recipients)) != len(recipients):
            raise ValueError("必须显式指定不重复的接收者")
        if any(recipient not in conversation.member_ids for recipient in recipients):
            raise ValueError("接收者不属于会话")
        if not isinstance(message.content, str) or not message.content.strip():
            raise ValueError("消息不能为空")
        snapshot = replace(message, recipient_ids=recipients, artifact_ids=tuple(message.artifact_ids))
        # IDs are globally unique across this router; reject replay instead of delivering twice.
        if any(snapshot.id == old.id for messages in self._messages.values() for old in messages):
            raise ValueError("消息已经投递")
        self._messages[conversation.id].append(snapshot)
        return snapshot

    def history(self, actor_id: str, conversation_id: str) -> tuple[Message, ...]:
        self._conversation_for(actor_id, conversation_id)
        return tuple(message for message in self._messages[conversation_id]
                     if message.sender_id == actor_id or actor_id in message.recipient_ids)

    def inbox(self, actor_id: str, conversation_id: str) -> tuple[Message, ...]:
        return tuple(message for message in self.history(actor_id, conversation_id)
                     if actor_id in message.recipient_ids)

    def snapshot(self):
        from src.orchestration.models import to_record
        return {"conversations": [to_record(c) for c in self._conversations.values()],
                "messages": [to_record(m) for messages in self._messages.values() for m in messages]}

    def restore(self, state):
        # Validate into a temporary router before replacing current state.
        restored = MessageRouter(self._registry)
        for record in state["conversations"]:
            conversation = Conversation(**{**record, "member_ids": tuple(record["member_ids"])})
            restored.create_conversation(conversation.member_ids[0], conversation)
        for record in state["messages"]:
            message = Message(**{**record, "recipient_ids": tuple(record["recipient_ids"]),
                                  "artifact_ids": tuple(record["artifact_ids"])})
            restored.send(message.sender_id, message)
        self._conversations, self._messages = restored._conversations, restored._messages
