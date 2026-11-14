import tempfile
import unittest
from pathlib import Path

from src.orchestration.models import Action, ToolResult
from src.hitl.service import ExecutionContext, HumanApprovalService
from src.hitl.store import ApprovalStore
from src.tools.executor import ToolExecutor


class FakeGit:
    def __init__(self):
        self.calls = 0

    def push(self, remote="origin", branch=None):
        self.calls += 1
        return ToolResult(True, output=f"pushed {remote} {branch or 'HEAD'}")

    def commit(self, message, paths=()):
        return ToolResult(True, output="committed")


class ExecutorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="agentlab-executor-")
        self.addCleanup(self.temp.cleanup)
        self.workspace = Path(self.temp.name) / "workspace"
        self.workspace.mkdir()
        self.store = ApprovalStore(Path(self.temp.name) / "approval.sqlite")
        self.service = HumanApprovalService(self.store)
        self.git = FakeGit()
        self.executor = ToolExecutor(self.workspace, self.service, git=self.git)
        self.context = ExecutionContext("task-1", "coder", "subtask-1", 1)

    def test_sensitive_action_waits_and_runs_only_after_approval(self):
        action = Action("git_push", {"remote": "origin", "branch": "role2"})
        waiting = self.executor.execute_action(self.context, action)
        self.assertEqual(waiting.status, "WAITING_APPROVAL")
        self.assertIsNotNone(waiting.request_id)
        self.assertEqual(self.git.calls, 0)

        self.service.decide_approval("task-1", waiting.request_id, "approve")
        executed = self.executor.execute_action(self.context, action, waiting.request_id)
        self.assertEqual(executed.status, "SUCCEEDED")
        self.assertEqual(self.git.calls, 1)

        repeated = self.executor.execute_action(self.context, action, waiting.request_id)
        self.assertEqual(repeated.status, "SUCCEEDED")
        self.assertEqual(self.git.calls, 1)

    def test_changed_parameter_cannot_reuse_approval(self):
        action = Action("git_push", {"remote": "origin", "branch": "role2"})
        waiting = self.executor.execute_action(self.context, action)
        self.service.decide_approval("task-1", waiting.request_id, "approve")
        changed = Action("git_push", {"remote": "origin", "branch": "main"})
        outcome = self.executor.execute_action(self.context, changed, waiting.request_id)
        self.assertEqual(outcome.status, "MISMATCH")
        self.assertEqual(self.git.calls, 0)

    def test_rejected_action_never_executes(self):
        action = Action("git_push", {"remote": "origin", "branch": "role2"})
        waiting = self.executor.execute_action(self.context, action)
        self.service.decide_approval("task-1", waiting.request_id, "reject", "manual review")
        outcome = self.executor.execute_action(self.context, action, waiting.request_id)
        self.assertEqual(outcome.status, "REJECTED")
        self.assertEqual(self.git.calls, 0)

    def test_inflight_execution_is_not_repeated(self):
        action = Action("git_push", {"remote": "origin", "branch": "role2"})
        waiting = self.executor.execute_action(self.context, action)
        self.service.decide_approval("task-1", waiting.request_id, "approve")
        execution, created = self.service.begin_execution(
            self.context, action, request_id=waiting.request_id
        )
        self.assertTrue(created)
        outcome = self.executor.execute_action(self.context, action, waiting.request_id)
        self.assertEqual(outcome.status, "UNKNOWN")
        self.assertEqual(self.git.calls, 0)
        self.assertEqual(self.service.get_execution(execution["id"])["status"], "UNKNOWN")

    def test_normal_file_tool_is_executed_and_recorded(self):
        outcome = self.executor.execute_action(
            self.context,
            Action("write_file", {"path": "result.md", "content": "hello"}),
        )
        self.assertEqual(outcome.status, "SUCCEEDED")
        self.assertIsNotNone(outcome.execution_id)
        self.assertEqual((self.workspace / "result.md").read_text(encoding="utf-8"), "hello")


if __name__ == "__main__":
    unittest.main()
