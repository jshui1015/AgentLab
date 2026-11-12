import unittest
from dataclasses import replace

from src.orchestration.models import AgentProfile, Conversation, Message
from src.orchestration.registry import AgentRegistry
from src.orchestration.router import MessageRouter


class MessagingTests(unittest.TestCase):
    def setUp(self):
        self.registry = AgentRegistry()
        self.registry.register_human()
        for name in ("supervisor", "coder", "verifier"):
            self.registry.register(AgentProfile(name, name, (name,), ("read_file",)))
        self.router = MessageRouter(self.registry)
        self.group = self.router.create_conversation("human:user", Conversation(
            ("human:user", "supervisor", "coder", "verifier")))
        self.private = self.router.create_conversation("human:user", Conversation(
            ("human:user", "coder"), kind="direct"))

    def test_registry_lookup_capability_and_permissions(self):
        self.assertEqual(self.registry.find("coder")[0].id, "coder")
        self.assertTrue(self.registry.allows_tool("coder", "read_file"))
        self.assertFalse(self.registry.allows_tool("coder", "git_push"))
        with self.assertRaises(ValueError):
            self.registry.register(AgentProfile("coder", "duplicate"))
        with self.assertRaises(ValueError):
            self.registry.get("unknown")

    def test_private_message_never_appears_in_group(self):
        self.router.send("human:user", Message(self.private.id, "human:user", ("coder",), "secret"))
        self.assertEqual(self.router.inbox("coder", self.private.id)[0].content, "secret")
        self.assertEqual(self.router.history("coder", self.group.id), ())
        with self.assertRaises(ValueError):
            self.router.history("verifier", self.private.id)

    def test_agents_exchange_messages_with_explicit_group_recipients(self):
        message = Message(self.group.id, "supervisor", ("coder", "verifier"), "work")
        self.router.send("supervisor", message)
        self.assertEqual(len(self.router.inbox("coder", self.group.id)), 1)
        self.assertEqual(len(self.router.inbox("verifier", self.group.id)), 1)
        self.assertEqual(self.router.history("human:user", self.group.id), ())
        self.router.send("coder", Message(self.group.id, "coder", ("supervisor",), "done"))
        self.assertEqual(self.router.inbox("supervisor", self.group.id)[0].content, "done")

    def test_invalid_delivery_is_atomic_and_replay_is_rejected(self):
        good = Message(self.group.id, "coder", ("supervisor",), "hello")
        for message in (replace(good, sender_id="verifier"),
                        replace(good, recipient_ids=()),
                        replace(good, recipient_ids=("supervisor", "outsider")),
                        replace(good, recipient_ids=("supervisor", "supervisor"))):
            with self.assertRaises(ValueError):
                self.router.send("coder", message)
        self.assertEqual(self.router.inbox("supervisor", self.group.id), ())
        self.router.send("coder", good)
        with self.assertRaises(ValueError):
            self.router.send("coder", good)
        self.assertEqual(len(self.router.inbox("supervisor", self.group.id)), 1)

    def test_unknown_and_outsider_cannot_create_or_send(self):
        with self.assertRaises(ValueError):
            self.router.create_conversation("coder", Conversation(("coder", "unknown")))
        with self.assertRaises(ValueError):
            self.router.send("verifier", Message(self.private.id, "verifier", ("coder",), "intrude"))

    def test_returned_history_cannot_be_mutated(self):
        recipients = ["supervisor"]
        self.router.send("coder", Message(self.group.id, "coder", recipients, "hello"))
        recipients.append("human:user")
        self.assertEqual(self.router.inbox("human:user", self.group.id), ())

    def test_conversations_only_lists_registered_memberships(self):
        owned = self.router.conversations("human:user")
        self.assertEqual({c.id for c in owned}, {self.group.id, self.private.id})
        self.assertEqual([c.id for c in self.router.conversations("verifier")], [self.group.id])
        with self.assertRaisesRegex(ValueError, "未注册"):
            self.router.conversations("outsider")
