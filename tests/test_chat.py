import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from src.application import chat
from src.cli import chat as cli_chat
from src.cli.app import main, build_parser
from src.llm.deepseek import ModelAPIError


class ChatApplicationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        patcher = patch.object(chat, "PROJECT_ROOT", self.root)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = Mock()
        patcher = patch.object(chat, "_client", return_value=self.client)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_followup_and_resume_keep_history_without_saving_credentials(self):
        self.client.complete.side_effect = ["第一轮回答", "第二轮回答"]
        first = chat.create_chat()
        self.assertEqual(first.reply("我叫小明"), "第一轮回答")
        resumed = chat.resume_chat(first.session_id)
        self.assertEqual(resumed.reply("我叫什么？"), "第二轮回答")
        messages = self.client.complete.call_args.args[0]
        self.assertEqual([m["role"] for m in messages], ["system", "user", "assistant", "user"])
        self.assertEqual(messages[1]["content"], "我叫小明")
        self.assertEqual(len(resumed.history()), 4)
        saved = resumed.store.load()
        self.assertEqual(set(saved), {"version", "kind", "session_id", "messages", "turns", "timeline"})
        copy = resumed.history()
        copy[0]["content"] = "changed"
        self.assertEqual(resumed.history()[0]["content"], "我叫小明")

    def test_failed_or_empty_response_does_not_pollute_context(self):
        session = chat.create_chat()
        self.client.complete.side_effect = ModelAPIError("timeout")
        with self.assertRaises(ModelAPIError):
            session.reply("失败消息")
        self.assertEqual(session.history(), [])
        self.client.complete.side_effect = None
        self.client.complete.return_value = " "
        with self.assertRaises(ValueError):
            session.reply("空回复")
        self.assertEqual(session.history(), [])
        self.client.complete.return_value = "恢复正常"
        session.reply("新消息")
        self.assertEqual(len(self.client.complete.call_args.args[0]), 2)

    def test_bounded_context_retains_full_persisted_history(self):
        session = chat.create_chat()
        self.client.complete.return_value = "answer"
        with patch.object(chat, "MAX_CONTEXT_TURNS", 2):
            for i in range(5):
                session.reply(f"message-{i}")
        sent = self.client.complete.call_args.args[0]
        self.assertEqual(len(sent), 6)  # system, two prior pairs, latest user
        self.assertEqual(sent[1]["content"], "message-2")
        self.assertEqual(len(session.history()), 10)
        with patch.object(chat, "MAX_CONTEXT_CHARS", len(chat.SYSTEM_PROMPT) + 20):
            session.reply("next")
        self.assertLessEqual(len(self.client.complete.call_args.args[0]), 4)

    def test_clear_and_invalid_messages(self):
        session = chat.create_chat()
        self.client.complete.return_value = "answer"
        session.reply("hello")
        session.clear()
        self.assertEqual(chat.resume_chat(session.session_id).history(), [])
        for text in ("", "  ", None, "x" * (chat.MAX_MESSAGE_CHARS + 1)):
            with self.assertRaises(ValueError):
                session.reply(text)
        self.assertEqual(self.client.complete.call_count, 1)

    def test_missing_invalid_and_corrupt_sessions(self):
        for session_id in ("../outside", "", "A" * 32):
            with self.assertRaises(ValueError):
                chat.resume_chat(session_id)
        with self.assertRaises(FileNotFoundError):
            chat.resume_chat("a" * 32)
        session = chat.create_chat()
        session.store.path.write_bytes(b"broken")
        with self.assertRaises(ValueError):
            chat.resume_chat(session.session_id)

    def test_concurrent_session_objects_reload_latest_turns(self):
        first = chat.create_chat()
        second = chat.resume_chat(first.session_id)
        self.client.complete.return_value = "answer"
        first.reply("one")
        second.reply("two")
        self.assertEqual([m["content"] for m in first.history() if m["role"] == "user"], ["one", "two"])
        with first.store.lease(), self.assertRaises(ValueError):
            second.reply("must not duplicate")


class ChatCliTests(unittest.TestCase):
    def invoke(self, inputs, session=None, args=None):
        session = session or Mock(session_id="a" * 32)
        out, err = io.StringIO(), io.StringIO()
        with patch.object(cli_chat, "create_chat", return_value=session), \
             patch("builtins.input", side_effect=inputs), \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(args or ["chat"])
        return code, out.getvalue(), err.getvalue(), session

    def test_parser_and_multiturn_dialogue(self):
        self.assertEqual(build_parser().parse_args(["chat"]).command, "chat")
        session = Mock(session_id="a" * 32)
        session.reply.side_effect = ["你好", "上次回复"]
        code, out, err, _ = self.invoke(["你好", "继续", "/exit"], session)
        self.assertEqual(code, 0)
        self.assertIn("Assistant: 你好", out)
        self.assertEqual([c.args[0] for c in session.reply.call_args_list], ["你好", "继续"])

    def test_commands_blank_lines_and_unknown_command_do_not_call_model(self):
        session = Mock(session_id="a" * 32)
        session.history.return_value = [{"role": "user", "content": "old"}]
        code, out, err, _ = self.invoke([" ", "/help", "/history", "/clear", "/unknown", "/quit"], session)
        self.assertEqual(code, 0)
        session.reply.assert_not_called()
        session.clear.assert_called_once()
        self.assertIn("You: old", out)
        self.assertIn("Unknown command", err)

    def test_errors_do_not_exit_or_claim_success(self):
        session = Mock(session_id="a" * 32)
        session.reply.side_effect = [ModelAPIError("timeout"), "ok"]
        code, out, err, _ = self.invoke(["first", "retry", "/exit"], session)
        self.assertEqual(code, 0)
        self.assertIn("timeout", err)
        self.assertIn("Assistant: ok", out)

    def test_eof_interrupt_and_resume(self):
        self.assertEqual(self.invoke([EOFError()])[0], 0)
        self.assertEqual(self.invoke([KeyboardInterrupt()])[0], 130)
        session = Mock(session_id="b" * 32)
        with patch.object(cli_chat, "resume_chat", return_value=session) as resume:
            self.assertEqual(self.invoke(["/exit"], session, ["chat", "--session-id", "b" * 32])[0], 0)
            resume.assert_called_once_with("b" * 32)

    def test_only_explicit_run_command_calls_task_application(self):
        result = {"run_id": "c" * 32, "status": "SUCCEEDED", "workspace": "/example"}
        session = Mock(session_id="a" * 32)
        session.reply.return_value = "可以用 /run 执行任务"
        with patch.object(cli_chat, "start_run", return_value=result) as run:
            code, out, err, _ = self.invoke(["帮我运行代码", "/run tasks/word_count.json --max-revisions 0", "/exit"], session)
            self.assertEqual(code, 0)
            run.assert_called_once_with(Path("tasks/word_count.json"), 0)
            self.assertIn(result["run_id"], out)

    def test_invalid_run_arguments_keep_chat_alive(self):
        with patch.object(cli_chat, "start_run") as run:
            self.assertEqual(self.invoke(["/run", "/run tasks/a.json --max-revisions 9", "/exit"])[0], 0)
            run.assert_not_called()
