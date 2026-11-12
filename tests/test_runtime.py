import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from src.cli.main import execute_action, run_demo
from src.orchestration.models import Action, Task, ToolResult
from src.sandbox.runner import DockerRunner
from src.tools.files import FileTools


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="agentlab-unit-")
        self.addCleanup(self.temp.cleanup)
        self.workspace = Path(self.temp.name) / "workspace"
        self.files = FileTools(self.workspace)

    def word_count_task(self):
        self.files.write_file("input.txt", "agent team agent\n")
        return Task("word count", self.workspace, name="word_count",
                    input_files=("input.txt",), output_files=("result.md",),
                    validator="word_count")

    def test_utf8_file_roundtrip(self):
        result = self.files.write_file("nested/report.md", "中文结果")
        self.assertTrue(result.success, result.error)
        self.assertEqual(self.files.read_file("nested/report.md").output, "中文结果")

    def test_rejects_paths_outside_workspace(self):
        outside = Path(self.temp.name) / "outside.txt"
        for path in ("../outside.txt", str(outside)):
            with self.subTest(path=path):
                self.assertFalse(self.files.write_file(path, "blocked").success)
        self.assertFalse(outside.exists())

    def test_unknown_or_invalid_actions_do_not_execute(self):
        runner = Mock()
        for action in (Action("shell"), Action("run_python", {"path": 42})):
            self.assertFalse(execute_action(action, self.files, runner).success)
        runner.run_python.assert_not_called()

    def test_finish_checks_report_content(self):
        self.files.write_file("result.md", "- agent: 200\n- team: 100\n")
        self.assertFalse(execute_action(Action("finish"), self.files, Mock()).success)

    def test_tool_failure_stops_loop_and_is_recorded(self):
        runner = Mock()
        runner.run_python.return_value = ToolResult(False, error="example execution failure")
        task = self.word_count_task()
        summary = run_demo(task, runner=runner)
        self.assertEqual(task.status, "FAILED")
        self.assertEqual(summary["error"], "example execution failure")
        self.assertEqual([e["action"] for e in summary["events"]],
                         ["read_file", "write_file", "run_python"])
        saved = json.loads((self.workspace / "run.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["status"], "FAILED")

    def test_loop_passes_result_back_and_enforces_budget(self):
        agent = Mock()
        agent.next_action.return_value = Action("write_file", {"path": "a.txt", "content": "a"})
        task = Task("word count", self.workspace)
        summary = run_demo(task, agent=agent, max_steps=2)
        self.assertEqual(task.status, "FAILED")
        self.assertIn("上限", summary["error"])
        first, second = agent.next_action.call_args_list
        self.assertIsNone(first.args[1])
        self.assertTrue(second.args[1].success)

    def test_timeout_removes_only_the_named_container(self):
        self.files.write_file("slow.py", "import time\ntime.sleep(60)\n")
        with patch("src.sandbox.runner.subprocess.run") as run:
            run.side_effect = [
                subprocess.TimeoutExpired("docker", 1),
                subprocess.CompletedProcess([], 0, "removed", ""),
            ]
            result = DockerRunner(timeout=1).run_python(self.workspace, "slow.py")
        self.assertFalse(result.success)
        self.assertIn("超过", result.error)
        command = run.call_args_list[0].args[0]
        name = command[command.index("--name") + 1]
        self.assertEqual(run.call_args_list[1].args[0], ["docker", "rm", "--force", name])

    @unittest.skipUnless(os.name == "posix", "POSIX user mapping")
    def test_container_matches_host_user_without_relaxing_isolation(self):
        self.files.write_file("example.py", "print('ok')\n")
        with patch("src.sandbox.runner.subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, "ok", "")
            result = DockerRunner().run_python(self.workspace, "example.py")
        self.assertTrue(result.success)
        command = run.call_args.args[0]
        self.assertEqual(command[command.index("--user") + 1], f"{os.getuid()}:{os.getgid()}")
        self.assertEqual(command[command.index("--cap-drop") + 1], "ALL")
        self.assertEqual(command[command.index("--network") + 1], "none")
        self.assertIn("--read-only", command)

    def test_nonzero_script_exit_is_failure(self):
        self.files.write_file("bad.py", "raise RuntimeError('broken')\n")
        with patch("src.sandbox.runner.subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess([], 1, "", "broken")
            result = DockerRunner().run_python(self.workspace, "bad.py")
        self.assertFalse(result.success)
        self.assertEqual(result.error, "broken")


if __name__ == "__main__":
    unittest.main()
