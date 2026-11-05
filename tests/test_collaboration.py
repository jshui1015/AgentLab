import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from src.orchestration.collaboration import Collaboration
from src.orchestration.models import Task, ToolResult


class CollaborationTests(unittest.TestCase):
    def run_case(self, plan, verdict=True, output="1\n"):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "input.txt").write_text("hello\n")
            clients = [Mock(), Mock(), Mock()]
            clients[0].complete.return_value = plan
            clients[1].complete.side_effect = [
                '{"name":"write_file","arguments":{"path":"a.py","content":"print(1)"}}',
                '{"name":"run_python","arguments":{"path":"a.py"}}',
                '{"name":"finish","arguments":{}}'] * 2
            clients[2].complete.return_value = json.dumps({"passed": verdict, "feedback": "review"})
            runner = Mock()
            def execute(*args):
                (root / "result.txt").write_text(output)
                return ToolResult(True)
            runner.run_python.side_effect = execute
            team = Collaboration(*clients, max_attempts=1)
            task = Task("count lines", root, input_files=("input.txt",),
                        output_files=("result.txt",), validator="line_count")
            result = team.run(task, runner)
            self.assertTrue((root / "collaboration.json").is_file())
            return result, clients, runner

    def test_success_has_dependencies_and_scoped_model_context(self):
        result, clients, _ = self.run_case('{"coder_goal":"write","verifier_goal":"review"}')
        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertEqual(result["subtasks"][1]["dependencies"], [result["subtasks"][0]["id"]])
        context = json.loads(clients[2].complete.call_args.args[0][1]["content"])
        self.assertTrue(all("verifier" in m["recipient_ids"] or m["sender_id"] == "verifier" for m in context))
        self.assertNotIn('"content": "write"', json.dumps(context))

    def test_bad_plan_executes_no_tools(self):
        result, _, runner = self.run_case('{}')
        self.assertEqual(result["status"], "FAILED")
        runner.run_python.assert_not_called()

    def test_verifier_rejection_fails_overall_task(self):
        result, _, _ = self.run_case('{"coder_goal":"write","verifier_goal":"review"}', verdict=False)
        self.assertEqual(result["status"], "FAILED")

    def test_hard_failure_cannot_be_overridden_by_judge(self):
        result, clients, _ = self.run_case('{"coder_goal":"write","verifier_goal":"review"}', output="999\n")
        self.assertEqual(result["status"], "FAILED")
        clients[2].complete.assert_not_called()

    def test_revision_feedback_reaches_coder_and_attempts_are_saved(self):
        from src.llm.scripted import ScriptedClient
        from src.agents.mock import LINE_COUNT_SCRIPT
        plan = ScriptedClient(['{"coder_goal":"count","verifier_goal":"review"}'])
        actions = []
        for _ in range(2):
            actions.extend([json.dumps({"name": "write_file", "arguments": {
                "path": "count.py", "content": LINE_COUNT_SCRIPT}}),
                '{"name":"run_python","arguments":{"path":"count.py"}}',
                '{"name":"finish","arguments":{}}'])
        coder = Mock(wraps=ScriptedClient(actions))
        judge = ScriptedClient(['{"passed":false,"feedback":"请复查输出"}',
                                '{"passed":true,"feedback":"通过"}'])
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "input.txt").write_text("hello\n")
            runner = Mock()
            def execute(*args):
                (root / "result.txt").write_text("1\n")
                return ToolResult(True)
            runner.run_python.side_effect = execute
            task = Task("count", root, input_files=("input.txt",),
                        output_files=("result.txt",), validator="line_count")
            result = Collaboration(plan, coder, judge).run(task, runner)
            self.assertEqual(result["status"], "SUCCEEDED")
            self.assertEqual(len(result["attempts"]), 2)
            self.assertEqual(result["subtasks"][0]["attempt_count"], 2)
            self.assertIn("请复查输出", json.dumps(coder.complete.call_args.args[0], ensure_ascii=False))

    def test_failed_tools_recover_within_bounded_action_loop(self):
        from src.cli.main import run_demo
        from src.agents.json_agent import JsonAgent
        from src.llm.scripted import ScriptedClient
        client = ScriptedClient(['{"name":"run_python","arguments":{"path":"a.py"}}',
                                 '{"name":"run_python","arguments":{"path":"a.py"}}',
                                 '{"name":"finish","arguments":{}}'])
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "input.txt").write_text("hello\n")
            (root / "result.txt").write_text("1\n")
            runner = Mock()
            runner.run_python.side_effect = [ToolResult(False, error="SyntaxError"), ToolResult(True)]
            task = Task("count", root, input_files=("input.txt",),
                        output_files=("result.txt",), validator="line_count")
            result = run_demo(task, JsonAgent(client), runner, recover_tool_errors=True)
            self.assertEqual(result["status"], "SUCCEEDED")
            self.assertEqual(result["error"], "")

    def test_repeated_verifier_failure_exhausts_budget(self):
        from src.llm.scripted import ScriptedClient
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "input.txt").write_text("hello\n")
            actions = ['{"name":"run_python","arguments":{"path":"a.py"}}',
                       '{"name":"finish","arguments":{}}'] * 2
            runner = Mock()
            def execute(*args):
                (root / "result.txt").write_text("1\n")
                return ToolResult(True)
            runner.run_python.side_effect = execute
            team = Collaboration(ScriptedClient(['{"coder_goal":"count","verifier_goal":"review"}']),
                ScriptedClient(actions), ScriptedClient(['{"passed":false,"feedback":"bad"}']*2))
            result = team.run(Task("count", root, input_files=("input.txt",),
                output_files=("result.txt",), validator="line_count"), runner)
            self.assertEqual(result["status"], "FAILED")
            self.assertIn("耗尽", result["error"])
            self.assertEqual(len(result["attempts"]), 2)
