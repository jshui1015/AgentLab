import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from src.agents.json_agent import JsonAgent
from src.cli.main import run_demo
from src.config import load_settings
from src.llm.actions import ActionParseError, parse_action
from src.llm.scripted import ScriptedClient
from src.orchestration.models import Task, ToolResult


class ActionParserTests(unittest.TestCase):
    def test_valid_actions(self):
        examples = [
            {"name": "read_file", "arguments": {"path": "input.txt"}},
            {"name": "write_file", "arguments": {"path": "demo.py", "content": "print('中文')"}},
            {"name": "run_python", "arguments": {"path": "demo.py"}},
            {"name": "finish", "arguments": {}},
        ]
        for value in examples:
            with self.subTest(value=value):
                action = parse_action(json.dumps(value, ensure_ascii=False))
                self.assertEqual(action.name, value["name"])
                self.assertEqual(action.arguments, value["arguments"])

    def test_rejects_malformed_or_unsafe_action_shapes(self):
        responses = [
            "not json", '```json\n{"name":"finish","arguments":{}}\n```',
            "[]", "null", '{"name":"finish"}',
            '{"name":"shell","arguments":{"command":"echo no"}}',
            '{"name":"run_python","arguments":{"path":12}}',
            '{"name":"write_file","arguments":{"path":"demo.py"}}',
            '{"name":"finish","arguments":{"extra":"no"}}',
            '{"name":"finish","arguments":{},"extra":1}',
            '{"name":"finish","arguments":[]}',
            '{"name":[],"arguments":{}}',
            '{"name":"run_python","arguments":{"path":" "}}',
            '{"name":"finish","name":"run_python","arguments":{}}',
            '{"name":"finish","arguments":{},"x":NaN}',
            None,
        ]
        for response in responses:
            with self.subTest(response=response):
                with self.assertRaises(ActionParseError):
                    parse_action(response)


class JsonAgentTests(unittest.TestCase):
    def test_compact_document_followup_retains_constraints_and_latest_tool_result(self):
        client = Mock()
        client.complete.side_effect = [
            '{"name":"read_file","arguments":{"path":"previous/bulletin.md"}}',
            '{"name":"finish","arguments":{}}',
        ]
        task = Task("Retain the prior notice and correct only the capacity.", Path("unused"),
                    input_files=("previous/bulletin.md",), output_files=("bulletin_v2.md",))
        agent = JsonAgent(client)
        agent.compact_observations = True
        agent.next_action(task, None)
        agent.next_action(task, ToolResult(True, output="N3: capacity 24."))
        messages = client.complete.call_args.args[0]
        first, latest = json.loads(messages[1]["content"]), json.loads(messages[-1]["content"])
        self.assertEqual(first["goal"], task.goal)
        self.assertEqual(first["input_files"], ["previous/bulletin.md"])
        self.assertNotIn("goal", latest)
        self.assertNotIn("input_files", latest)
        self.assertEqual(latest["last_result"]["output"], "N3: capacity 24.")

    def test_agent_unwraps_one_fenced_action_without_relaxing_validation(self):
        task = Task("example", Path("unused"))
        client = ScriptedClient(['```json\n{"name":"finish","arguments":{}}\n```'])
        self.assertEqual(JsonAgent(client).next_action(task, None).name, "finish")
        for response in ('prose\n```json\n{"name":"finish","arguments":{}}\n```',
                         '```json\n{"name":"shell","arguments":{}}\n```'):
            with self.subTest(response=response), self.assertRaises(ActionParseError):
                JsonAgent(ScriptedClient([response]), max_format_retries=0).next_action(task, None)

    def test_corrects_one_malformed_response(self):
        client = ScriptedClient(["bad JSON", '{"name":"finish","arguments":{}}'])
        agent = JsonAgent(client)
        action = agent.next_action(Task("example", Path("unused")), None)
        self.assertEqual(action.name, "finish")
        self.assertTrue(any("格式校验失败" in m["content"] for m in agent.history))

    def test_documentation_node_only_sees_and_emits_granted_actions(self):
        client = Mock()
        client.complete.side_effect = [
            '{"name":"run_python","arguments":{"path":"verify_readme.py"}}',
            '{"name":"finish","arguments":{}}',
        ]
        agent = JsonAgent(client)
        agent.set_action_scope(("read_file", "write_file"))
        result = agent.next_action(Task("Write README", Path("unused")), None)

        first_prompt = client.complete.call_args_list[0].args[0][0]["content"]
        self.assertIn("- read_file", first_prompt)
        self.assertIn("- finish", first_prompt)
        self.assertNotIn("- run_python", first_prompt)
        self.assertNotIn("- git_push", first_prompt)
        self.assertIn("不要重复读取同一路径", first_prompt)
        self.assertIn("run_python", client.complete.call_args.args[0][-1]["content"])
        self.assertEqual(result.name, "finish")

    def test_repeated_invalid_response_fails_without_tool_execution(self):
        client = Mock()
        client.complete.return_value = '{"name":"shell","arguments":{}}'
        runner = Mock()
        with tempfile.TemporaryDirectory() as folder:
            task = Task("example", Path(folder))
            summary = run_demo(task, agent=JsonAgent(client), runner=runner)
            self.assertEqual(summary["status"], "FAILED")
            self.assertIn("格式重试次数已用完", summary["error"])
            self.assertEqual(summary["events"], [])
            self.assertFalse((Path(folder) / "word_count.py").exists())
        self.assertEqual(client.complete.call_count, 2)
        runner.run_python.assert_not_called()

    def test_previous_action_and_tool_error_are_sent_to_client(self):
        client = Mock()
        client.complete.side_effect = [
            '{"name":"run_python","arguments":{"path":"demo.py"}}',
            '{"name":"write_file","arguments":{"path":"demo.py","content":"print(1)"}}',
        ]
        task = Task("fix script", Path("unused"))
        agent = JsonAgent(client)
        agent.next_action(task, None)
        action = agent.next_action(task, ToolResult(False, error="SyntaxError"))
        request = client.complete.call_args.args[0]
        observation = json.loads(request[-1]["content"])
        self.assertEqual(observation["goal"], task.goal)
        self.assertEqual(observation["last_result"]["error"], "SyntaxError")
        self.assertFalse(observation["last_result"]["success"])
        self.assertTrue(any(m["role"] == "assistant" and "run_python" in m["content"]
                            for m in request))
        self.assertEqual(action.name, "write_file")

    def test_history_window_scales_to_keep_declared_file_reads_visible(self):
        client = Mock()
        client.complete.return_value = '{"name":"finish","arguments":{}}'
        task = Task(
            "write docs",
            Path("unused"),
            input_files=tuple(f"input{i}.py" for i in range(8)),
            output_files=("README.md", "DESIGN_NOTES.md"),
        )
        agent = JsonAgent(client)
        read_output = "relevant source details " * 200
        agent.history.extend([
            {"role": "assistant", "content": json.dumps({
                "name": "read_file", "arguments": {"path": "models.py"},
            })},
            {"role": "user", "content": json.dumps({
                "task_id": task.id,
                "last_result": {"success": True, "output": read_output},
            })},
            *({"role": "user", "content": "intervening action"} for _ in range(10)),
        ])

        self.assertEqual(agent.next_action(task, None).name, "finish")
        model_messages = client.complete.call_args.args[0]
        self.assertEqual(json.loads(model_messages[2]["content"])["last_result"]["output"], read_output)

    def test_does_not_share_history_between_tasks(self):
        agent = JsonAgent(ScriptedClient(['{"name":"finish","arguments":{}}']))
        agent.next_action(Task("first", Path("unused")), None)
        with self.assertRaisesRegex(ValueError, "一个任务"):
            agent.next_action(Task("second", Path("unused")), None)


class ConfigTests(unittest.TestCase):
    def test_offline_defaults_need_no_key(self):
        with tempfile.TemporaryDirectory() as folder:
            settings = load_settings(Path(folder), {})
        self.assertEqual(settings.agent, "mock")
        self.assertEqual(settings.api_key, "")

    def test_environment_overrides_dotenv_and_key_is_not_in_repr(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / ".env").write_text(
                '# example\nAGENTLAB_AGENT="mock"\nLLM_API_KEY=example-only-test-value\n',
                encoding="utf-8",
            )
            settings = load_settings(root, {"AGENTLAB_AGENT": "json-mock"})
        self.assertEqual(settings.agent, "json-mock")
        self.assertEqual(settings.api_key, "example-only-test-value")
        self.assertNotIn("example-only-test-value", repr(settings))

    def test_unsupported_provider_and_mode_are_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            for environment in ({"LLM_PROVIDER": "openai"}, {"AGENTLAB_AGENT": "llm"}):
                with self.subTest(environment=environment):
                    with self.assertRaises(ValueError):
                        load_settings(Path(folder), environment)


if __name__ == "__main__":
    unittest.main()
