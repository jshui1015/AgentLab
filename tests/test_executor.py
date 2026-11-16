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

    def test_reporter_can_create_and_update_a_declared_source_draft_in_one_turn(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        from src.orchestration.models import Task
        from src.orchestration.tool_loop import run_tool_loop

        task = Task("Write sources", self.workspace, output_files=("sources.md",), validator="agent")
        context = ExecutionContext("task-1", "reporter", "subtask-1", 1)
        executor = ToolExecutor(self.workspace, self.service, execution_phase="coder")
        actions = [Action("write_file", {"path": "sources.md", "content": "First source"}),
                   Action("update_file", {"path": "sources.md", "content": "Verified source"}),
                   Action("finish", {})]
        agent = SimpleNamespace(history=[], next_action=Mock(side_effect=actions))
        result = run_tool_loop(task, agent, executor, context)
        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertEqual((self.workspace / "sources.md").read_text(), "Verified source")

    def test_dependency_retry_rechecks_approval_and_preserves_action(self):
        from unittest.mock import patch

        from src.sandbox.dependencies import DependencyRecovery, recovery_import_map
        from src.tools.executor import ExecutionOutcome

        state = {"image": "initial", "dependencies": {"runtime": [], "test": []},
                 "import_map": recovery_import_map('{"custom_module":"custom-distribution==1.0"}')}
        recovery = DependencyRecovery(state)
        executor = ToolExecutor(self.workspace, self.service, dependency_recovery=recovery)
        action = Action("run_python", {"path": "check.py"})
        missing = ToolResult(False, error="ModuleNotFoundError: No module named 'custom_module'")
        waiting = ExecutionOutcome(None, "WAITING_APPROVAL", ToolResult(False), "new-approval")
        def switch(failure, workspace):
            self.assertEqual(failure["module"], "custom_module")
            state.update(image="prepared", supplement={"status": "SUCCEEDED"})
            return True

        with patch.object(recovery, "supplement", side_effect=switch), patch.object(
            executor, "_execute_action",
            side_effect=[ExecutionOutcome("old-execution", "FAILED", missing, "old-approval"), waiting],
        ) as execute:
            result = executor.execute_action(self.context, action, "old-approval")
        self.assertEqual(result.request_id, "new-approval")
        self.assertEqual(execute.call_args_list[0].args, (self.context, action, "old-approval"))
        self.assertEqual(execute.call_args_list[1].args, (self.context, action))
        self.assertEqual(executor.runner.image, "prepared")
        self.assertEqual(state["supplement"]["previous_request_id"], "old-approval")

    def test_missing_pytest_reports_context_and_stops_after_one_retry(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        from src.orchestration.models import Task
        from src.orchestration.tool_loop import run_tool_loop
        from src.tools.executor import ExecutionOutcome

        task = Task("Write tests", self.workspace)
        failure = ToolResult(False, error="Traceback (most recent call last):\n"
                                          "ModuleNotFoundError: No module named 'pytest'")
        executor = SimpleNamespace(runner=self.executor.runner, execute_action=Mock(
            return_value=ExecutionOutcome(None, "FAILED", failure)))
        action = Action("run_python", {"path": "test_app.py"})
        agent = SimpleNamespace(history=[], next_action=Mock(side_effect=[action, action]))
        result = run_tool_loop(task, agent, executor, self.context)
        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(executor.execute_action.call_count, 2)
        self.assertIn("unittest", result["error"])
        self.assertEqual(result["events"][-1]["missing_dependency"], {
            "module": "pytest", "image": "python:3.13-slim", "script": "test_app.py",
        })

    def test_writing_test_with_tempfile_defers_review_until_execution(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from src.orchestration.models import Task
        from src.orchestration.tool_loop import run_tool_loop

        task = Task("Write a persistence test", self.workspace,
                    output_files=("test_storage.py",), validator="agent")
        source = "from tempfile import TemporaryDirectory\n"
        agent = SimpleNamespace(history=[], next_action=Mock(side_effect=[
            Action("write_file", {"path": "test_storage.py", "content": source}),
            Action("finish", {}),
        ]))
        result = run_tool_loop(task, agent, self.executor, self.context, revise_generated_tests=True)
        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertEqual(result["events"][0]["status"], "SUCCEEDED")
        self.assertEqual(self.service.list_requests(self.context.task_id), [])

    def test_revision_seeded_document_can_be_revised_without_approval(self):
        from hashlib import sha256
        from types import SimpleNamespace
        from unittest.mock import Mock
        from src.orchestration.models import Task
        from src.orchestration.tool_loop import run_tool_loop

        task = Task("Fix the user guide", self.workspace, output_files=("README.md",), validator="agent")
        path = self.workspace / "README.md"
        path.write_bytes(b"old draft")
        executor = ToolExecutor(self.workspace, self.service, execution_phase="coder")
        agent = SimpleNamespace(history=[], next_action=Mock(side_effect=[
            Action("write_file", {"path": "README.md", "content": "corrected draft"}),
            Action("finish", {}),
        ]))
        result = run_tool_loop(task, agent, executor, self.context,
                               inherited_draft_digests={"README.md": sha256(b"old draft").hexdigest()})
        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertEqual(path.read_text(encoding="utf8"), "corrected draft")
        self.assertEqual(self.service.list_requests(self.context.task_id), [])

    def test_named_agent_can_update_its_unchanged_draft_but_not_an_external_edit(self):
        from hashlib import sha256

        executor = ToolExecutor(self.workspace, self.service, execution_phase="coder")
        context = ExecutionContext("task-1", "reporter", "subtask-1", 1)
        draft = self.workspace / "sources.md"
        draft.write_bytes(b"first draft")
        action = Action("update_file", {"path": "sources.md", "content": "second draft"})
        digest = sha256(b"first draft").hexdigest()
        outcome = executor.execute_action(context, action, draft_digest=digest)
        self.assertEqual(outcome.status, "SUCCEEDED")
        self.assertEqual(draft.read_text(), "second draft")
        waiting = executor.execute_action(context, action, draft_digest=digest)
        self.assertEqual(waiting.status, "WAITING_APPROVAL")

    def test_identical_approved_read_only_python_reuses_result_but_changed_binding_waits(self):
        import json
        from unittest.mock import patch

        action = Action("run_python", {"path": "test_demo.py"})
        first = Action(action.name, {**action.arguments, "runtime_binding": json.dumps({
            "workspace": str(self.workspace), "digest": "first"
        })})
        request = self.service.request_approval(self.context, first)
        self.service.decide_approval("task-1", request["id"], "approve")
        execution, _ = self.service.begin_execution(self.context, first, request["id"])
        self.service.finish_execution(execution["id"], "SUCCEEDED", ToolResult(True, output="passed"))
        with patch.object(self.executor, "_bound_action", return_value=(first, True)), \
             patch.object(self.executor, "_dispatch") as dispatch:
            result = self.executor.execute_action(self.context, action)
        self.assertEqual(result.execution_id, execution["id"])
        self.assertEqual(result.result.output, "passed")
        dispatch.assert_not_called()

        changed = Action(action.name, {**action.arguments, "runtime_binding": json.dumps({
            "workspace": str(self.workspace), "digest": "changed"
        })})
        with patch.object(self.executor, "_bound_action", return_value=(changed, True)):
            result = self.executor.execute_action(self.context, action)
        self.assertEqual(result.status, "WAITING_APPROVAL")
        self.assertNotEqual(result.request_id, request["id"])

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
