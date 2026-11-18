import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.application import runs, messaging
from src.cli.app import main, build_parser
from src.orchestration.checkpoints import CheckpointStore
from src.orchestration.models import AgentProfile, Conversation
from src.orchestration.registry import AgentRegistry
from src.orchestration.router import MessageRouter


class CliMessagingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.run_id = "a" * 32
        patcher = patch.object(runs, "PROJECT_ROOT", self.root)
        patcher.start()
        self.addCleanup(patcher.stop)
        registry = AgentRegistry()
        registry.register_human()
        for name in ("coder", "verifier"):
            registry.register(AgentProfile(name, name))
        router = MessageRouter(registry)
        self.group = router.create_conversation("human:user", Conversation(("human:user", "coder", "verifier")))
        self.direct = router.create_conversation("human:user", Conversation(("human:user", "coder"), kind="direct"))
        self.path = self.root / "runs" / self.run_id / "checkpoint.sqlite"
        store = CheckpointStore(self.path)
        store.save({"task_id": self.run_id, "phase": "safe", "nodes": [], "revisions": 0,
                    "negotiation": {"router": router.snapshot()}})

    def invoke(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = main(list(args))
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def test_commands_and_explicit_repeated_receivers_parse(self):
        args = build_parser().parse_args(["send", "--run-id", self.run_id, "--conversation", self.group.id,
                                          "--to", "coder", "--to", "verifier", "--text", "hello"])
        self.assertEqual(args.actor, "human:user")
        self.assertEqual(args.to, ["coder", "verifier"])
        for command in ("conversations", "messages", "send"):
            with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as caught:
                main([command, "--help"])
            self.assertEqual(caught.exception.code, 0)

    def test_cli_cannot_impersonate_an_agent(self):
        for command in ("conversations", "messages", "send"):
            code, _, err = self.invoke(command, "--run-id", self.run_id, "--actor", "coder")
            self.assertEqual(code, 2)
            self.assertIn("human:user", err)

    def test_list_send_and_read_private_messages(self):
        code, out, err = self.invoke("conversations", "--run-id", self.run_id)
        self.assertEqual(code, 0)
        self.assertIn(self.direct.id, out)
        self.assertIn("direct", out)
        code, out, err = self.invoke("send", "--run-id", self.run_id, "--conversation", self.direct.id,
                                      "--to", "coder", "--text", "请检查空堆")
        self.assertEqual(code, 0)
        self.assertIn("Message delivered:", out)
        code, out, err = self.invoke("messages", "--run-id", self.run_id, "--conversation", self.direct.id)
        self.assertEqual(code, 0)
        self.assertIn("human:user", out)
        self.assertIn("请检查空堆", out)
        self.assertNotIn("请检查空堆", self.invoke("messages", "--run-id", self.run_id, "--conversation", self.group.id)[1])

    def test_query_commands_do_not_modify_checkpoint_or_initialize_models(self):
        before = (self.path.read_bytes(), self.path.stat().st_mtime_ns, sorted(p.name for p in self.path.parent.iterdir()))
        with patch.object(runs, "create_agent", side_effect=AssertionError("model called")):
            self.assertEqual(self.invoke("conversations", "--run-id", self.run_id)[0], 0)
            self.assertEqual(self.invoke("messages", "--run-id", self.run_id, "--conversation", self.group.id)[0], 0)
        self.assertEqual(before, (self.path.read_bytes(), self.path.stat().st_mtime_ns, sorted(p.name for p in self.path.parent.iterdir())))

    def test_empty_history_unknown_ids_and_unsafe_send_are_clear(self):
        self.assertIn("No visible messages.", self.invoke("messages", "--run-id", self.run_id, "--conversation", self.group.id)[1])
        self.assertNotEqual(self.invoke("messages", "--run-id", self.run_id, "--conversation", "unknown")[0], 0)
        self.assertNotEqual(self.invoke("conversations", "--run-id", "../outside")[0], 0)
        store = CheckpointStore(self.path)
        saved = store.load()
        saved["phase"] = "handler:code"
        store.save(saved)
        code, _, err = self.invoke("send", "--run-id", self.run_id, "--conversation", self.group.id,
                                   "--to", "coder", "--text", "hello")
        self.assertNotEqual(code, 0)
        self.assertIn("不安全", err)

    def test_handlers_delegate_to_application_with_human_identity(self):
        with patch.object(messaging, "list_conversations", return_value=[]) as service:
            self.invoke("conversations", "--run-id", self.run_id)
            service.assert_called_once_with(self.run_id, "human:user")
        with patch.object(messaging, "list_visible_messages", return_value=[]) as service:
            self.invoke("messages", "--run-id", self.run_id, "--conversation", self.group.id)
            service.assert_called_once_with(self.run_id, "human:user", self.group.id)
        with patch.object(messaging, "send_message", return_value={"id": "test-id"}) as service:
            self.invoke("send", "--run-id", self.run_id, "--conversation", self.group.id,
                        "--to", "coder", "--to", "verifier", "--text", "hello")
            service.assert_called_once_with(self.run_id, "human:user", self.group.id, ("coder", "verifier"), "hello")
