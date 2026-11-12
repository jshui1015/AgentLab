"""Real checkpoint/Router tests, without models or external services."""
import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.application import runs, messaging
from src.orchestration.checkpoints import CheckpointStore
from src.orchestration.models import AgentProfile, Conversation, Message, SubTask
from src.orchestration.negotiation import Negotiator
from src.orchestration.registry import AgentRegistry
from src.orchestration.router import MessageRouter
from src.llm.scripted import ScriptedClient


class ApplicationMessagingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.run_id = "a" * 32
        patcher = patch.object(runs, "PROJECT_ROOT", self.root)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.workspace = self.root / "runs" / self.run_id
        self.store = CheckpointStore(self.workspace / "checkpoint.sqlite")
        self.registry = AgentRegistry()
        self.registry.register_human()
        self.agents = ("supervisor", "researcher", "coder", "verifier")
        for role in self.agents:
            self.registry.register(AgentProfile(role, role))
        self.router = MessageRouter(self.registry)
        self.group = self.router.create_conversation("supervisor", Conversation(("human:user", *self.agents)))
        self.direct = {role: self.router.create_conversation("human:user", Conversation(("human:user", role), kind="direct"))
                       for role in self.agents}
        self.foreign = self.router.create_conversation("coder", Conversation(("coder", "verifier"), kind="direct"))
        self.saved = {"task_id": self.run_id, "phase": "safe", "nodes": [], "revisions": 0,
                      "results": {"completed": {"success": True}}, "continuations": {"paused": {"keep": "unchanged"}},
                      "metadata": {"keep": "metadata"},
                      "negotiation": {"conversation_id": self.group.id, "sessions": {}, "events": [],
                                      "router": self.router.snapshot()}}
        self.store.save(self.saved)

    def send(self, text="message", conversation=None, recipients=("coder",)):
        return messaging.send_message(self.run_id, "human:user", conversation or self.direct["coder"].id, recipients, text)

    def disk_state(self):
        return {str(p.relative_to(self.workspace)): (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
                for p in self.workspace.rglob("*")}

    def test_human_can_list_group_and_own_private_conversations_only(self):
        conversations = messaging.list_conversations(self.run_id)
        self.assertEqual(len(conversations), 5)
        self.assertEqual({c["id"] for c in conversations}, {self.group.id, *(c.id for c in self.direct.values())})
        self.assertNotIn(self.foreign.id, [c["id"] for c in conversations])
        with self.assertRaisesRegex(ValueError, "无权访问"):
            messaging.list_visible_messages(self.run_id, "human:user", self.foreign.id)

    def test_coder_private_and_targeted_group_messages_are_isolated(self):
        private = self.send("private-coder")
        group = self.send("targeted-coder", self.group.id)
        self.send("private-verifier", self.direct["verifier"].id, ("verifier",))
        router = messaging._restore_router(runs.read_run_checkpoint(self.run_id))
        negotiate = Negotiator(router, self.group.id, {})
        coder = negotiate.visible_messages("coder", self.run_id)
        verifier = negotiate.visible_messages("verifier", self.run_id)
        self.assertEqual({m["id"] for m in coder}, {private["id"], group["id"]})
        self.assertEqual([m["content"] for m in verifier], ["private-verifier"])
        self.assertNotIn("private-coder", [m.content for m in router.history("coder", self.group.id)])
        self.assertEqual(messaging.list_visible_messages(self.run_id, "human:user", self.direct["coder"].id)[0]["content"], "private-coder")

    def test_receivers_identity_and_content_are_validated_without_checkpoint_changes(self):
        before = self.store.path.read_bytes()
        for actor in ("coder", "human:other", None):
            for operation in (lambda: messaging.list_conversations(self.run_id, actor),
                              lambda: messaging.list_visible_messages(self.run_id, actor, self.group.id),
                              lambda: messaging.send_message(self.run_id, actor, self.group.id, ("coder",), "message")):
                with self.assertRaises(ValueError):
                    operation()
        for recipients in ((), ("coder", "coder"), ("verifier",), ("unknown",), "coder", (None,)):
            with self.assertRaises(ValueError):
                self.send(recipients=recipients)
        for text in ("", " ", None):
            with self.assertRaises(ValueError):
                self.send(text=text)
        self.assertEqual(before, self.store.path.read_bytes())

    def test_sends_survive_reload_keep_old_messages_and_preserve_all_other_state(self):
        first, second = self.send("first"), self.send("second")
        self.assertNotEqual(first["id"], second["id"])
        saved = runs.read_run_checkpoint(self.run_id)
        records = messaging.list_visible_messages(self.run_id, "human:user", self.direct["coder"].id)
        self.assertEqual([r["content"] for r in records], ["first", "second"])
        self.assertEqual(saved["results"], self.saved["results"])
        self.assertEqual(saved["continuations"], self.saved["continuations"])
        self.assertEqual(saved["metadata"], self.saved["metadata"])
        self.assertEqual(saved["negotiation"]["sessions"], {})
        self.assertEqual(saved["version"], 1)

    def test_safe_phase_and_shared_graph_lock_are_required(self):
        for phase in ("handler:code", "unknown:code", "delegation"):
            self.store.save({**self.saved, "phase": phase})
            before = self.disk_state()
            with self.assertRaisesRegex(ValueError, "不安全"):
                self.send()
            self.assertEqual(before, self.disk_state())
        self.store.save(self.saved)
        with self.store.lease():
            before = self.store.path.read_bytes()
            with self.assertRaisesRegex(ValueError, "另一个进程"):
                self.send()
            self.assertEqual(before, self.store.path.read_bytes())

    def test_writer_reloads_snapshot_after_lock_instead_of_losing_intervening_changes(self):
        original_lease = CheckpointStore.lease
        from contextlib import contextmanager
        @contextmanager
        def lease(store):
            saved = store.load()
            saved["metadata"]["arrived_after_preflight"] = True
            store.save(saved)
            with original_lease(store):
                yield
        with patch.object(CheckpointStore, "lease", lease):
            self.send()
        self.assertTrue(self.store.load()["metadata"]["arrived_after_preflight"])

    def test_queries_are_read_only_and_never_load_models(self):
        self.send()
        before = self.disk_state()
        with patch.object(CheckpointStore, "__init__", side_effect=AssertionError("store initialized")), \
             patch.object(runs, "create_agent", side_effect=AssertionError("model initialized")):
            messaging.list_conversations(self.run_id)
            messaging.list_visible_messages(self.run_id, "human:user", self.direct["coder"].id)
        self.assertEqual(before, self.disk_state())

    def test_old_run_has_clear_error_without_migration(self):
        old = copy.deepcopy(self.saved)
        old["negotiation"]["router"] = {"conversations": [{"id": "legacy", "kind": "group", "member_ids": list(self.agents)}], "messages": []}
        self.store.save(old)
        before = self.store.path.read_bytes()
        for operation in (lambda: messaging.list_conversations(self.run_id), lambda: self.send()):
            with self.assertRaisesRegex(ValueError, "旧运行不会自动迁移"):
                operation()
        self.assertEqual(before, self.store.path.read_bytes())

    def test_missing_corrupt_and_malformed_checkpoints_fail_without_creation(self):
        for run_id in ("../outside", "b" * 32):
            with self.assertRaises((ValueError, FileNotFoundError)):
                messaging.list_conversations(run_id)
        self.store.path.unlink()
        before = self.disk_state()
        with self.assertRaisesRegex(ValueError, "没有可用检查点"):
            self.send()
        self.assertEqual(before, self.disk_state())
        self.store.path.write_bytes(b"not a database")
        with self.assertRaisesRegex(ValueError, "无法读取检查点"):
            messaging.list_conversations(self.run_id)
        self.store.path.unlink()
        for negotiation in (None, {"router": {}}, {"router": {"conversations": [None], "messages": []}}):
            self.store = CheckpointStore(self.store.path)
            self.store.save({**self.saved, "negotiation": negotiation})
            with self.assertRaises(ValueError):
                messaging.list_conversations(self.run_id)

    def test_negotiation_after_restore_receives_human_private_message_without_other_private_data(self):
        self.send("human-to-coder")
        self.send("human-to-verifier", self.direct["verifier"].id, ("verifier",))
        saved = runs.read_run_checkpoint(self.run_id)
        router = MessageRouter(self.registry)
        client = ScriptedClient(['{"name":"accept_task","arguments":{}}'])
        captured = []
        original_complete = client.complete
        def complete(messages):
            captured.append(str(messages))
            return original_complete(messages)
        client.complete = complete
        negotiator = Negotiator(router, "restored-by-checkpoint", {"coder": client})
        negotiator.restore(saved["negotiation"])
        node = SubTask(self.run_id, "work", ("done",), assigned_agent_id="coder")
        self.assertTrue(negotiator(node, {})["accepted"])
        self.assertIn("human-to-coder", captured[0])
        self.assertNotIn("human-to-verifier", captured[0])
