"""Natural-language routing tests with real session/task persistence, no API."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from src.application import assistant, chat, runs
from src.cli.app import main
from src.llm.deepseek import ModelEmptyResponse
from src.llm.scripted import ScriptedClient


def task_intent():
    return {"kind": "task", "task": {"name": "min_heap", "goal": "实现最小堆并执行测试",
        "inputs": {}, "outputs": ["heap.py", "test_heap.py", "README.md"], "validator": "agent"}}


class AssistantTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.client = Mock()
        for patcher in (patch.object(chat, "PROJECT_ROOT", self.root),
                        patch.object(runs, "PROJECT_ROOT", self.root),
                        patch.object(chat, "_client", return_value=self.client)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.session = assistant.create_assistant()
        self.run_id = "c" * 32

    def run_result(self, path, max_revisions, on_started):
        on_started(self.run_id)
        return {"run_id": self.run_id, "status": "SUCCEEDED", "workspace": str(self.root / "runs" / self.run_id)}

    def test_question_answer_does_not_generate_or_execute_task(self):
        self.client.complete.return_value = json.dumps({"kind": "answer", "content": "最小堆的根是最小值"})
        with patch.object(runs, "start_run") as execute:
            self.assertEqual(self.session.reply("最小堆是什么？"), "最小堆的根是最小值")
            execute.assert_not_called()
        self.assertFalse((self.root / "tasks").exists())

    def test_explicit_request_generates_valid_task_and_records_result(self):
        self.client.complete.return_value = json.dumps(task_intent())
        event = Mock()
        self.session.on_task_started = event
        with patch.object(runs, "start_run", side_effect=self.run_result) as execute:
            answer = self.session.reply("帮我实现一个最小堆")
        args, kwargs = execute.call_args
        definition = json.loads(args[0].read_text())
        self.assertEqual(definition["inputs"], {})
        self.assertEqual(definition["validator"], "agent")
        self.assertEqual(definition["memory_mode"], "on")
        self.assertIn("帮我实现一个最小堆", definition["goal"])
        self.assertEqual(kwargs["max_revisions"], 1)
        self.assertIn("Task status: SUCCEEDED", answer)
        self.assertIn("[heap.py](#artifact-", answer)
        event.assert_called_once_with(self.run_id)
        self.assertNotIn("pending_task", self.session.session.store.load())
        self.assertEqual(self.session.history()[-1]["content"], answer)

    def test_clarification_and_execution_result_survive_resume_and_followup(self):
        self.client.complete.return_value = json.dumps({"kind": "clarify", "content": "需要生成什么内容？"})
        with patch.object(runs, "start_run") as execute:
            self.session.reply("帮我创建一个文档")
            execute.assert_not_called()
        resumed = assistant.resume_assistant(self.session.session_id)
        self.client.complete.return_value = json.dumps(task_intent())
        with patch.object(runs, "start_run", side_effect=self.run_result):
            resumed.reply("写一份最小堆实现与测试说明")
        sent = self.client.complete.call_args.args[0]
        self.assertEqual(sent[1]["content"], "帮我创建一个文档")
        self.assertEqual(sent[2]["content"], "需要生成什么内容？")
        self.client.complete.return_value = json.dumps({"kind": "answer", "content": "结果已保存"})
        resumed.reply("刚才运行结果是什么？")
        self.assertIn(self.run_id, str(self.client.complete.call_args.args[0]))

    def test_invalid_plan_is_repaired_once_before_execution(self):
        self.client.complete.side_effect = ["not JSON", json.dumps(task_intent())]
        with patch.object(runs, "start_run", side_effect=self.run_result) as execute:
            self.session.reply("帮我实现最小堆")
        self.assertEqual(self.client.complete.call_count, 2)
        self.assertEqual(execute.call_count, 1)

    def test_empty_followup_gets_one_transport_retry_without_modifying_history(self):
        def reply(content):
            return json.dumps({"kind": "answer", "content": content})
        self.client.complete.side_effect = [reply("ACK"), ModelEmptyResponse("empty"), reply("Cedar-27")]
        first = "For this chat our mascot is Cedar-27."
        followup = "What name did I give you? Reply only with the name."
        with patch.object(runs, "start_run") as execute:
            self.assertEqual(self.session.reply(first), "ACK")
            self.assertEqual(self.session.reply(followup), "Cedar-27")
            execute.assert_not_called()
        original, retry = (entry.args[0] for entry in self.client.complete.call_args_list[1:])
        self.assertEqual(original[-1]["content"], followup)
        self.assertEqual(retry[1:-1], original[1:-1])
        self.assertIn("not the envelope", retry[0]["content"])
        self.assertIn("content field", retry[-1]["content"])
        self.assertEqual([entry["content"] for entry in self.session.history()],
                         [first, "ACK", followup, "Cedar-27"])

    def test_two_empty_responses_stop_without_execution_or_partial_history(self):
        self.client.complete.side_effect = [ModelEmptyResponse("empty"), ModelEmptyResponse("still empty")]
        with patch.object(runs, "start_run") as execute, self.assertRaisesRegex(ModelEmptyResponse, "still empty"):
            self.session.reply("What is a message queue?")
        self.assertEqual(self.client.complete.call_count, 2)
        self.assertEqual(self.session.history(), [])
        execute.assert_not_called()

    def test_task_produced_after_empty_response_executes_only_once(self):
        self.client.complete.side_effect = [ModelEmptyResponse("empty"), json.dumps(task_intent())]
        with patch.object(runs, "start_run", side_effect=self.run_result) as execute:
            result = self.session.reply("帮我实现一个最小堆")
        self.assertIn("Task status: SUCCEEDED", result)
        self.assertEqual(self.client.complete.call_count, 2)
        execute.assert_called_once()
        definition = json.loads(execute.call_args.args[0].read_text())
        self.assertEqual(definition["original_user_request"], "帮我实现一个最小堆")

    def test_unsafe_or_invalid_task_never_writes_config_or_executes(self):
        bad_values = [dict(inputs={"secret.txt": "../../.env"}), dict(validator="word_count"),
                      dict(outputs=["../secret.py"]), dict(outputs=["/tmp/secret.py"]),
                      dict(outputs=["C:\\secret.py"]), dict(outputs=["verification_tests/a.py"]),
                      dict(outputs=["README.md", "readme.md"]), dict(outputs=["a.py", "a.py/b.txt"]),
                      dict(outputs=["script.sh"]), dict(outputs=[]), dict(name="../../overwrite")]
        for bad in bad_values:
            plan = task_intent()
            plan["task"].update(bad)
            self.client.complete.side_effect = None
            self.client.complete.return_value = json.dumps(plan)
            with self.subTest(bad=bad), patch.object(runs, "start_run") as execute:
                with self.assertRaises(ValueError):
                    self.session.reply("生成任务")
                execute.assert_not_called()
            self.assertFalse((self.root / "tasks").exists())

    def test_malformed_intents_do_not_dispatch(self):
        for value in ('[]', '{"kind":[]}', '{"kind":"answer","content":""}',
                      '{"kind":"answer","kind":"task","task":{}}',
                      '{"kind":"shell","content":"ls"}', '{"kind":"task","task":{},"approval":true}'):
            self.client.complete.return_value = value
            with self.subTest(value=value), patch.object(runs, "start_run") as execute:
                with self.assertRaises(ValueError):
                    self.session.reply("test")
                execute.assert_not_called()
        self.assertEqual(self.session.history(), [])

    def test_failed_execution_is_reported_as_failed_and_preserved(self):
        self.client.complete.return_value = json.dumps(task_intent())
        def fail(path, max_revisions, on_started):
            result = self.run_result(path, max_revisions, on_started)
            return {**result, "status": "FAILED", "error": "verification failed"}
        with patch.object(runs, "start_run", side_effect=fail):
            answer = self.session.reply("实现最小堆")
        self.assertIn("FAILED", answer)
        self.assertIn("verification failed", answer)
        self.assertNotIn("已通过验收", answer)
        self.assertIn("FAILED", self.session.history()[-1]["content"])

    def test_startup_error_still_returns_known_run_link(self):
        self.client.complete.return_value = json.dumps(task_intent())
        def fail(path, max_revisions, on_started):
            on_started(self.run_id)
            raise ValueError("missing key")
        with patch.object(runs, "start_run", side_effect=fail):
            answer = self.session.reply("实现最小堆")
        self.assertIn("missing key", answer)
        self.assertIn(self.run_id, answer)
        self.assertNotIn("pending_task", self.session.session.store.load())

    def test_interrupted_task_is_not_automatically_restarted(self):
        self.client.complete.return_value = json.dumps(task_intent())
        def interrupted(path, max_revisions, on_started):
            on_started(self.run_id)
            raise KeyboardInterrupt()
        with patch.object(runs, "start_run", side_effect=interrupted):
            with self.assertRaises(KeyboardInterrupt):
                self.session.reply("实现最小堆")
        self.assertEqual(self.session.session.store.load()["pending_task"]["run_id"], self.run_id)
        resumed = assistant.resume_assistant(self.session.session_id)
        with patch.object(runs, "start_run") as execute, \
             patch.object(runs, "get_run_status", return_value={"status": "RUNNING", "workspace": "/example", "checkpoint_phase": "handler:code"}), \
             patch.object(self.client, "complete", side_effect=AssertionError("unnecessary model call")):
            answer = resumed.reply("继续")
            execute.assert_not_called()
        self.assertIn("不会重复启动", answer)
        self.assertIn(self.run_id, answer)
        # A progress/recovery turn must not erase the original in-flight request.
        self.assertIn("pending_task", resumed.session.store.load())

    def test_generated_directory_cannot_escape_via_symlink(self):
        (self.root / "tasks").mkdir()
        # A symlink outside the project root must be rejected before writes.
        with tempfile.TemporaryDirectory() as external:
            try:
                (self.root / "tasks" / "generated").symlink_to(external, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("当前环境不支持创建目录符号链接")
            self.client.complete.return_value = json.dumps(task_intent())
            with patch.object(runs, "start_run") as execute:
                with self.assertRaisesRegex(ValueError, "越出"):
                    self.session.reply("实现最小堆")
                execute.assert_not_called()
            self.assertEqual(list(Path(external).iterdir()), [])

    def test_cli_natural_language_dispatches_without_slash_command(self):
        self.client.complete.return_value = json.dumps(task_intent())
        out = io.StringIO()
        with patch("builtins.input", side_effect=["帮我实现一个最小堆", "/exit"]), \
             patch.object(runs, "start_run", side_effect=self.run_result) as execute, \
             contextlib.redirect_stdout(out):
            self.assertEqual(main(["chat"]), 0)
        self.assertEqual(execute.call_count, 1)
        self.assertIn("Task started:", out.getvalue())
        self.assertIn("SUCCEEDED", out.getvalue())

    def test_generated_task_runs_through_real_graph_and_artifact_publication(self):
        intent = {"kind": "task", "task": {"name": "hello", "goal": "创建hello.md",
                  "inputs": {}, "outputs": ["hello.md"], "validator": "agent"}}
        self.client.complete.return_value = json.dumps(intent)
        plan = json.dumps({"requirement_ledger": [{
            "id": "R1", "requirement": "Create and save the hello document.",
            "origin": "user_request", "source_quote": "请生成hello文档并实际保存",
            "critical": True, "acceptance_criteria": ["contains hello"], "material_assumption": False,
        }], "subtasks": [
            {"id": "code", "goal": "创建hello.md", "capability": "coder", "dependencies": [],
             "inputs": [], "outputs": ["hello.md"], "acceptance_criteria": ["contains hello"]},
            {"id": "review", "goal": "检查内容", "capability": "verifier", "dependencies": ["code"],
             "inputs": ["hello.md"], "outputs": [], "acceptance_criteria": ["correct"]}]})
        accept = '{"name":"accept_task","arguments":{}}'
        agents = [SimpleNamespace(client=ScriptedClient(responses), history=[]) for responses in
                  ([plan], [], [accept], [accept], [])]
        def execute(task, *args, **kwargs):
            (task.workspace / "hello.md").write_text("hello")
            return {"status": "SUCCEEDED"}
        with patch.object(runs, "load_settings", return_value=object()), \
             patch.object(runs, "create_agent", side_effect=lambda *args: agents.pop(0)), \
             patch.object(runs, "run_tool_loop", side_effect=execute), \
             patch.object(runs, "verify_with_agent", return_value={"success": True}):
            answer = self.session.reply("请生成hello文档并实际保存")
        self.assertIn("SUCCEEDED", answer)
        outputs = list((self.root / "runs").glob("*/hello.md"))
        self.assertEqual(len(outputs), 1)
        self.assertEqual(outputs[0].read_text(), "hello")
        self.assertEqual(runs.get_run_metrics(outputs[0].parent.name)["completion_rate"], 1.0)
