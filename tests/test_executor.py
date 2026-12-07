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

    def test_unavailable_reads_stop_after_three_requests_even_with_other_reads(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        from src.orchestration.models import Task
        from src.orchestration.tool_loop import run_tool_loop

        (self.workspace / "app.py").write_text("pass\n", encoding="utf-8")
        task = Task("Write a dashboard", self.workspace, input_files=("app.py",),
                    output_files=("dashboard.html",), validator="agent")
        unavailable = Action("read_file", {"path": "models.py"})
        available = Action("read_file", {"path": "app.py"})
        agent = SimpleNamespace(history=[], next_action=Mock(side_effect=[
            unavailable, available, unavailable, available, unavailable,
        ]))
        with patch.object(self.executor, "execute_action", wraps=self.executor.execute_action) as execute:
            result = run_tool_loop(task, agent, self.executor, self.context)
        self.assertEqual(result["status"], "FAILED")
        self.assertIn("Repeated unavailable file read", result["error"])
        self.assertIn("Inputs: app.py", result["error"])
        self.assertEqual(len(result["events"]), 5)
        self.assertEqual(execute.call_count, 3)

    def test_first_unavailable_read_reports_inputs_and_allows_recovery(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from src.orchestration.models import Task
        from src.orchestration.tool_loop import run_tool_loop

        (self.workspace / "models.py").write_text("VALUE = 1\n", encoding="utf-8")
        task = Task("Write a dashboard", self.workspace, input_files=("models.py",),
                    output_files=("dashboard.html",), validator="agent")
        agent = SimpleNamespace(history=[], next_action=Mock(side_effect=[
            Action("read_file", {"path": "previous/models.py"}),
            Action("read_file", {"path": "models.py"}),
            Action("write_file", {"path": "dashboard.html", "content": "<p>Dashboard</p>"}),
            Action("finish", {}),
        ]))
        result = run_tool_loop(task, agent, self.executor, self.context)
        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertIn("Inputs: models.py", result["events"][0]["result"]["error"])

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

    def test_test_entry_does_not_mount_delivery_files_as_writable(self):
        from unittest.mock import patch

        class Runner:
            def execution_config(self):
                return {"image": "fixture"}

            def run_snapshot(self, workspace, script, output_root, outputs):
                observed.append((script, outputs))
                return ToolResult(True)

        observed = []
        (self.workspace / "tests").mkdir()
        (self.workspace / "tests" / "test_report.py").write_text("assert True", encoding="utf8")
        (self.workspace / "check_dashboard.py").write_text("assert True", encoding="utf8")
        (self.workspace / "generate.py").write_text("print('report')", encoding="utf8")
        (self.workspace / "requirements.txt").write_text("existing", encoding="utf8")
        executor = ToolExecutor(self.workspace, self.service, runner=Runner(),
                                writable_outputs=("requirements.txt", "templates/index.html"))
        with patch.dict("os.environ", {"AGENTLAB_PYTHON_APPROVAL": "risk"}):
            for path in ("tests/test_report.py", "check_dashboard.py", "generate.py"):
                result = executor.execute_action(self.context, Action("run_python", {"path": path}))
                self.assertEqual(result.status, "SUCCEEDED")
        self.assertEqual(observed, [("tests/test_report.py", ()), ("check_dashboard.py", ()),
                                    ("generate.py", ("requirements.txt",))])
        self.assertEqual((self.workspace / "requirements.txt").read_text(encoding="utf8"), "existing")

    def test_code_outputs_remain_rejected_as_python_writable_outputs(self):
        from src.hitl.service import ExecutionContext
        from src.sandbox.execution_snapshot import ExecutionSnapshot

        class Runner:
            def execution_config(self):
                return {"image": "fixture"}

        (self.workspace / "generate.py").write_text("assert True", encoding="utf8")
        (self.workspace / "app.py").write_text("app = True", encoding="utf8")
        outputs = ("app.py",)
        executor = ToolExecutor(self.workspace, self.service, runner=Runner(), writable_outputs=outputs)
        with self.assertRaisesRegex(ValueError, "不能将代码或目录设为可写"):
            ExecutionSnapshot(self.workspace, "generate.py", executor.runner,
                              executor.python_writable_outputs("generate.py"),
                              context=ExecutionContext("task", "coder", "subtask", 1))

    def test_implementation_without_test_entry_is_not_prompted_to_create_smoke_runner(self):
        from types import SimpleNamespace
        from src.orchestration.models import Task
        from src.orchestration.tool_loop import run_tool_loop

        outputs = ("app.py", "templates/index.html", "README.md")
        for path in outputs:
            target = self.workspace / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("ready", encoding="utf8")
        task = Task("Implement the app", self.workspace, output_files=outputs, validator="agent")
        observed_history = []

        def finish_after_inspection(_task, _last_result):
            observed_history.extend(agent.history)
            return Action("finish", {})

        agent = SimpleNamespace(history=[], next_action=finish_after_inspection)
        result = run_tool_loop(task, agent, self.executor, self.context)
        self.assertEqual(result["status"], "SUCCEEDED")
        guidance = "\n".join(message["content"] for message in observed_history)
        self.assertIn("Do not create an extra test/smoke runner", guidance)
        self.assertNotIn("Consolidate applicable checks into one script", guidance)

    def test_declared_check_script_is_promoted_to_test_entry(self):
        from types import SimpleNamespace
        from src.orchestration.models import Task
        from src.orchestration.tool_loop import run_tool_loop

        output = "check_dashboard.py"
        (self.workspace / output).write_text("assert True", encoding="utf8")
        task = Task("Implement dashboard and execute its check", self.workspace,
                    output_files=(output,), validator="agent")
        observed_history = []

        def finish_after_inspection(_task, _last_result):
            observed_history.extend(agent.history)
            return Action("finish", {})

        agent = SimpleNamespace(history=[], next_action=finish_after_inspection)
        result = run_tool_loop(task, agent, self.executor, self.context)
        self.assertEqual(result["status"], "SUCCEEDED")
        guidance = "\n".join(message["content"] for message in observed_history)
        self.assertIn("Run the declared test entry point directly with run_python: check_dashboard.py.", guidance)
        self.assertNotIn("This node has no declared test entry point", guidance)

    def test_compacted_write_placeholder_is_rejected_without_writing(self):
        from types import SimpleNamespace
        from src.orchestration.models import Task
        from src.orchestration.tool_loop import run_tool_loop

        marker = "[已写入文件，正文已省略；sha256=" + "a" * 64 + "；需要时读取当前文件]"
        task = Task("Write a guide", self.workspace, output_files=("README.md",), validator="agent")
        calls = []

        def repeat_placeholder(_task, _last_result):
            calls.append(True)
            return Action("write_file", {"path": "README.md", "content": marker})

        agent = SimpleNamespace(history=[], next_action=repeat_placeholder)
        result = run_tool_loop(task, agent, self.executor, self.context)
        self.assertEqual(result["status"], "FAILED")
        self.assertIn("压缩占位符", result["error"])
        self.assertFalse((self.workspace / "README.md").exists())
        self.assertEqual(len(calls), 1)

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
