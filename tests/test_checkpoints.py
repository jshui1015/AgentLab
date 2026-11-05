import json
import tempfile
import unittest
import subprocess
import sys
from pathlib import Path
from src.orchestration.models import AgentProfile, Conversation, Message
from src.orchestration.registry import AgentRegistry
from src.orchestration.router import MessageRouter
from src.orchestration.negotiation import Negotiator
from src.orchestration.scheduler import GraphScheduler
from src.orchestration.checkpoints import CheckpointStore, RecoveryRequired
from src.llm.scripted import ScriptedClient


def plan():
    return json.dumps({"subtasks": [{"id": x, "goal": x, "capability": "coder",
        "dependencies": [] if x == "a" else ["a"], "acceptance_criteria": ["done"]} for x in ("a", "b")]})


class CheckpointTests(unittest.TestCase):
    def test_real_process_exit_resumes_from_sqlite(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"checkpoint.sqlite"
            script = '''
import os, sys
from src.orchestration.models import AgentProfile
from src.orchestration.registry import AgentRegistry
from src.orchestration.scheduler import GraphScheduler
from src.orchestration.checkpoints import CheckpointStore
registry = AgentRegistry()
registry.register(AgentProfile("coder", "coder", ("coder",)))
store = CheckpointStore(sys.argv[1])
save = store.save
def stop(payload):
    save(payload)
    if payload["phase"] == "safe" and "a" in payload["results"] and "b" not in payload["results"]:
        os._exit(23)
store.save = stop
GraphScheduler(registry, {"coder": lambda *args: {"success": True}}).run(sys.argv[2], "task", store)
'''
            process = subprocess.run([sys.executable, "-B", "-c", script, str(path), plan()],
                                     capture_output=True, timeout=15)
            self.assertEqual(process.returncode, 23, process.stderr)
            calls = []
            def handler(node, inputs):
                calls.append(node.id)
                return {"success": True}
            result = GraphScheduler(self.registry(), {"coder": handler}).run(
                plan(), "task", CheckpointStore(path), resume=True)
            self.assertEqual(calls, ["b"])
            self.assertEqual(result["status"], "SUCCEEDED")

    def registry(self):
        registry = AgentRegistry()
        for role in ("supervisor", "coder", "researcher"):
            registry.register(AgentProfile(role, role, (role,)))
        return registry

    def test_completed_nodes_are_not_replayed_after_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            store = CheckpointStore(Path(directory)/"checkpoint.sqlite")
            def stop_after_first(node, inputs):
                return {"success": True}
            original = store.save
            def save_and_stop(payload):
                original(payload)
                if payload["results"].get("a") and "b" not in payload["results"] and payload["phase"] == "safe":
                    raise KeyboardInterrupt()
            store.save = save_and_stop
            with self.assertRaises(KeyboardInterrupt):
                GraphScheduler(self.registry(), {"coder": stop_after_first}).run(plan(), "task", store)
            calls = []
            def resumed(node, inputs):
                calls.append(node.id)
                self.assertTrue(inputs["a"]["success"])
                return {"success": True}
            result = GraphScheduler(self.registry(), {"coder": resumed}).run(plan(), "task",
                CheckpointStore(store.path), resume=True)
            self.assertEqual(calls, ["b"])
            self.assertEqual(result["status"], "SUCCEEDED")

    def test_inflight_execution_is_never_automatically_repeated(self):
        with tempfile.TemporaryDirectory() as directory:
            store = CheckpointStore(Path(directory)/"checkpoint.sqlite")
            def crash(*args):
                raise KeyboardInterrupt()
            with self.assertRaises(KeyboardInterrupt):
                GraphScheduler(self.registry(), {"coder": crash}).run(plan(), "task", store)
            with self.assertRaises(RecoveryRequired):
                GraphScheduler(self.registry(), {"coder": lambda *a: self.fail("replayed")}).run(plan(), "task", store, resume=True)

    def test_negotiation_round_and_private_messages_survive_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            store = CheckpointStore(Path(directory)/"checkpoint.sqlite")
            registry = self.registry()
            router = MessageRouter(registry)
            chat = router.create_conversation("supervisor", Conversation(("supervisor", "coder", "researcher")))
            clients = {"coder": ScriptedClient(['{"name":"send_message","arguments":{"recipient_id":"researcher","content":"private"}}']),
                       "supervisor": ScriptedClient([]), "researcher": ScriptedClient([])}
            negotiate = Negotiator(router, chat.id, clients)
            original = store.save
            def save_and_stop(payload):
                original(payload)
                sessions = (payload["negotiation"] or {}).get("sessions", {})
                if sessions.get("a", {}).get("round") == 1 and payload["phase"] == "safe":
                    raise KeyboardInterrupt()
            store.save = save_and_stop
            handler = lambda *args: {"success": True}
            with self.assertRaises(KeyboardInterrupt):
                GraphScheduler(registry, {"coder": handler}, negotiator=negotiate).run(plan(), "task", store)
            # New runtime and new clients, not the original Python objects.
            registry2 = self.registry()
            router2 = MessageRouter(registry2)
            clients2 = {"coder": ScriptedClient(['{"name":"accept_task","arguments":{}}']*2),
                        "supervisor": ScriptedClient([]), "researcher": ScriptedClient([])}
            negotiate2 = Negotiator(router2, "restored-by-checkpoint", clients2)
            result = GraphScheduler(registry2, {"coder": handler}, negotiator=negotiate2).run(
                plan(), "task", CheckpointStore(store.path), resume=True)
            self.assertEqual(result["status"], "SUCCEEDED")
            self.assertEqual(negotiate2.events[1]["round"], 2)
            self.assertEqual(len([m for m in router2.inbox("researcher", chat.id) if m.content == "private"]), 1)
            self.assertNotIn("private", [m.content for m in router2.history("supervisor", chat.id)])

    def test_store_lock_prevents_two_writers(self):
        with tempfile.TemporaryDirectory() as directory:
            store = CheckpointStore(Path(directory)/"checkpoint.sqlite")
            with store.lease(), self.assertRaises(ValueError):
                with CheckpointStore(store.path).lease():
                    pass
