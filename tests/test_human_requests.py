"""Run-scoped request APIs and CLI backed by real role-2 SQLite services."""
import contextlib
import io
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from src.application import human_requests, runs
from src.cli.app import main, build_parser
from src.hitl.service import ExecutionContext, HumanApprovalService
from src.hitl.store import ApprovalStore
from src.orchestration.models import Action, ToolResult
from src.tools.executor import ToolExecutor


class HumanRequestsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        patcher = patch.object(runs, "PROJECT_ROOT", self.root)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.run_id = "a" * 32
        self.workspace = self.root / "runs" / self.run_id
        self.workspace.mkdir(parents=True)
        self.path = human_requests.approval_database_path(self.run_id)
        self.service = HumanApprovalService(ApprovalStore(self.path))
        self.context = ExecutionContext(self.run_id, "coder", "code", attempt=2)

    def clarification(self):
        return self.service.request_clarification(self.context, "输出 Markdown 还是 TXT？")

    def approval(self):
        return self.service.request_approval(self.context, Action("git_push", {"remote": "origin", "branch": "main"}))

    def invoke(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = main(list(args))
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def disk_state(self):
        return {str(p.relative_to(self.workspace)): (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
                for p in self.workspace.rglob("*")}

    def test_list_filters_and_renders_full_approval_context(self):
        clarification, approval = self.clarification(), self.approval()
        self.assertEqual({r["id"] for r in human_requests.list_requests(self.run_id)}, {clarification["id"], approval["id"]})
        code, out, err = self.invoke("requests", "--run-id", self.run_id)
        self.assertEqual((code, err), (0, ""))
        for text in (approval["id"], "approval", "clarification", "coder", "code", "Attempt", "PENDING",
                     "git_push", "origin", "main", "输出 Markdown"):
            self.assertIn(text, out)
        human_requests.decide_approval(self.run_id, approval["id"], "approve")
        self.assertEqual(len(human_requests.list_requests(self.run_id)), 1)
        self.assertEqual(len(human_requests.list_requests(self.run_id, None)), 2)
        self.assertEqual(len(human_requests.list_requests(self.run_id, "APPROVED")), 1)
        self.assertIn("APPROVED", self.invoke("requests", "--run-id", self.run_id, "--status", "ALL")[1])

    def test_read_only_queries_do_not_create_wal_shm_or_touch_files(self):
        self.approval()
        before = self.disk_state()
        with patch("src.application.runs.create_agent", side_effect=AssertionError("model called")), \
             patch("src.application.runs.resume_run", side_effect=AssertionError("resumed")), \
             patch.object(ApprovalStore, "_initialize", side_effect=AssertionError("initialized")):
            self.assertEqual(self.invoke("requests", "--run-id", self.run_id)[0], 0)
        self.assertEqual(before, self.disk_state())

    def test_read_only_snapshot_includes_committed_active_wal(self):
        with self.service.store._connect() as keeper:
            keeper.execute("SELECT count(*) FROM human_requests").fetchone()
            request = self.approval()
            self.assertTrue(Path(str(self.path) + "-wal").exists())
            before = self.disk_state()
            records = human_requests.list_requests(self.run_id)
            self.assertEqual([r["id"] for r in records], [request["id"]])
            self.assertEqual(before, self.disk_state())

    def test_read_only_store_rejects_mutations(self):
        request = self.clarification()
        service = HumanApprovalService(ApprovalStore(self.path, read_only=True))
        with self.assertRaises(sqlite3.OperationalError):
            service.answer_request(self.run_id, request["id"], "Markdown")
        self.assertEqual(self.service.get_request(self.run_id, request["id"])["status"], "PENDING")

    def test_answer_and_decisions_are_idempotent_and_conflicts_fail(self):
        request = self.clarification()
        first = human_requests.answer_request(self.run_id, request["id"], " Markdown ")
        second = human_requests.answer_request(self.run_id, request["id"], "Markdown")
        self.assertEqual(first, second)
        self.assertEqual(first["status"], "ANSWERED")
        with self.assertRaises(ValueError):
            human_requests.answer_request(self.run_id, request["id"], "TXT")
        approval = self.approval()
        first = human_requests.decide_approval(self.run_id, approval["id"], "approve", "checked")
        self.assertEqual(first, human_requests.decide_approval(self.run_id, approval["id"], "approve", "checked"))
        with self.assertRaises(ValueError):
            human_requests.decide_approval(self.run_id, approval["id"], "reject")
        another = self.service.request_approval(self.context, Action("delete_file", {"path": "unused.md"}))
        rejected = human_requests.decide_approval(self.run_id, another["id"], "reject", "keep file")
        self.assertEqual(rejected["status"], "REJECTED")
        self.assertEqual(rejected["reason"], "keep file")

    def test_cli_answer_approve_reject_save_without_calling_runtime(self):
        requests = [self.clarification(), self.approval(),
                    self.service.request_approval(self.context, Action("delete_file", {"path": "old.md"}))]
        with patch.object(runs, "start_run", side_effect=AssertionError("started")), \
             patch.object(runs, "resume_run", side_effect=AssertionError("resumed")), \
             patch.object(ToolExecutor, "execute_action", side_effect=AssertionError("executed")):
            for command, request, extra, expected in (
                ("answer", requests[0], ["--text", "Markdown"], "ANSWERED"),
                ("approve", requests[1], ["--reason", "checked"], "APPROVED"),
                ("reject", requests[2], ["--reason", "keep"], "REJECTED"),
            ):
                code, out, err = self.invoke(command, "--run-id", self.run_id, "--request-id", request["id"], *extra)
                self.assertEqual((code, err), (0, ""))
                self.assertIn(expected, out)
                self.assertIn("Decision saved. Use resume to continue execution.", out)
                self.assertIn("resume --run-id", out)
        with self.service.store._connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM executions").fetchone()[0], 0)

    def test_approval_from_cli_only_executes_when_tool_gateway_is_called_later(self):
        git = Mock()
        git.push.return_value = ToolResult(True, output="pushed locally")
        executor = ToolExecutor(self.workspace / "agent", self.service, git=git)
        action = Action("git_push", {"remote": "origin", "branch": "main"})
        pending = executor.execute_action(self.context, action)
        self.assertEqual(pending.status, "WAITING_APPROVAL")
        code, _, _ = self.invoke("approve", "--run-id", self.run_id, "--request-id", pending.request_id)
        self.assertEqual(code, 0)
        git.push.assert_not_called()
        first = executor.execute_action(self.context, action, approval_id=pending.request_id)
        second = executor.execute_action(self.context, action, approval_id=pending.request_id)
        self.assertEqual(first.status, "SUCCEEDED")
        self.assertEqual(first.execution_id, second.execution_id)
        git.push.assert_called_once()

    def test_wrong_request_type_and_cross_task_access_are_rejected(self):
        clarification, approval = self.clarification(), self.approval()
        with self.assertRaisesRegex(ValueError, "类型不匹配"):
            human_requests.answer_request(self.run_id, approval["id"], "yes")
        with self.assertRaisesRegex(ValueError, "类型不匹配"):
            human_requests.decide_approval(self.run_id, clarification["id"], "approve")
        foreign = self.service.request_clarification(ExecutionContext("b" * 32, "coder"), "private question")
        self.assertNotIn(foreign["id"], [r["id"] for r in human_requests.list_requests(self.run_id)])
        with self.assertRaisesRegex(ValueError, "不存在"):
            human_requests.answer_request(self.run_id, foreign["id"], "answer")

    def test_missing_database_and_unknown_runs_never_create_storage(self):
        run_id = "b" * 32
        workspace = self.root / "runs" / run_id
        workspace.mkdir()
        self.assertEqual(human_requests.list_requests(run_id), [])
        self.assertEqual(list(workspace.iterdir()), [])
        for command, extra in (("answer", ["--text", "reply"]), ("approve", []), ("reject", [])):
            code, _, err = self.invoke(command, "--run-id", run_id, "--request-id", "c" * 32, *extra)
            self.assertNotEqual(code, 0)
            self.assertIn("找不到审批数据库", err)
        self.assertEqual(list(workspace.iterdir()), [])
        for run_id in ("../outside", "z" * 32, "d" * 32):
            self.assertNotEqual(self.invoke("requests", "--run-id", run_id)[0], 0)
        self.assertFalse((self.root / "runs" / ("d" * 32)).exists())

    def test_invalid_ids_answers_statuses_and_decisions_fail(self):
        request = self.clarification()
        for request_id in ("../outside", "", None, "A" * 32):
            with self.assertRaises(ValueError):
                human_requests.answer_request(self.run_id, request_id, "text")
        for text in ("", " ", None):
            with self.assertRaises(ValueError):
                human_requests.answer_request(self.run_id, request["id"], text)
        for status in ("ALL", "unknown", []):
            with self.assertRaises(ValueError):
                human_requests.list_requests(self.run_id, status)
        for decision in ("yes", None, []):
            with self.assertRaises(ValueError):
                human_requests.decide_approval(self.run_id, request["id"], decision)
        with self.assertRaises(ValueError):
            human_requests.decide_approval(self.run_id, request["id"], "approve", reason=123)

    def test_corrupt_or_incomplete_database_has_readable_errors(self):
        for corrupt in (True, False):
            if corrupt:
                self.path.write_bytes(b"broken")
            else:
                self.path.unlink()
                with contextlib.closing(sqlite3.connect(self.path)) as db, db:
                    db.execute("CREATE TABLE unrelated(id TEXT)")
            before = self.disk_state()
            for command, extra in (("requests", []), ("answer", ["--request-id", "b" * 32, "--text", "reply"]),
                                   ("approve", ["--request-id", "b" * 32])):
                code, _, err = self.invoke(command, "--run-id", self.run_id, *extra)
                self.assertNotEqual(code, 0)
                self.assertNotIn("Traceback", err)
            self.assertEqual(before, self.disk_state())

    def test_symlinked_database_and_sidecar_are_rejected(self):
        target = self.root / "outside.sqlite"
        ApprovalStore(target)
        self.path.unlink()
        try:
            self.path.symlink_to(target)
        except (OSError, NotImplementedError):
            self.skipTest("当前环境不支持符号链接")
        with self.assertRaisesRegex(ValueError, "符号链接"):
            human_requests.list_requests(self.run_id)
        self.path.unlink()
        ApprovalStore(self.path)
        Path(str(self.path) + "-wal").symlink_to(target)
        with self.assertRaisesRegex(ValueError, "符号链接"):
            human_requests.list_requests(self.run_id)

    def test_unstable_read_snapshot_fails_without_writing_source(self):
        self.approval()
        before = self.disk_state()
        store = ApprovalStore(self.path, read_only=True)
        signature = store._signature()
        changed = (signature[0], (0, 0, 0, 0))
        with patch.object(store, "_signature", side_effect=[signature, changed] * 3):
            with self.assertRaisesRegex(ValueError, "正在变化"):
                store.list_requests(self.run_id)
        self.assertEqual(before, self.disk_state())

    def test_commands_are_registered_and_require_parameters(self):
        parser = build_parser()
        self.assertEqual(parser.parse_args(["requests", "--run-id", self.run_id]).status, "PENDING")
        for command in ("requests", "answer", "approve", "reject"):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                parser.parse_args([command])
        self.assertNotEqual(self.invoke("requests", "--run-id", self.run_id, "--status", "BAD")[0], 0)
