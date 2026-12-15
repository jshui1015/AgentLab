import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from src.application import app_controls, conversation_service, delivery_view
from src.cli import runs as cli_runs
from src.llm.deepseek import DeepSeekClient, ModelEmptyResponse, ModelResponseTruncated
from src.storage.conversation_store import ConversationStore, compact_result
from src.ui import gradio_app


class _FakeSSEResponse:
    def __init__(self, lines):
        self._lines = [line.encode("utf-8") if isinstance(line, str) else line for line in lines]

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def __iter__(self):
        return iter(self._lines)


class _FakeOpener:
    def __init__(self, lines):
        self.lines = lines
        self.requests = []

    def open(self, request, timeout=None):
        self.requests.append((request, timeout))
        return _FakeSSEResponse(self.lines)


class ConversationAdvancedFeaturesTests(unittest.TestCase):
    def test_compact_result_and_compact_database(self):
        raw = {
            "run_id": "a" * 32,
            "status": "SUCCEEDED",
            "proposal": "x" * 5000,
            "content": "y" * 3000,
            "run_events": [{"step": i, "payload": "z" * 1000} for i in range(20)],
            "graph": {"nodes": ["a", "b", "c"]},
            "results": {"impl": {"big": "y" * 5000}},
        }
        compacted = compact_result(raw)
        self.assertEqual(compacted["run_id"], "a" * 32)
        self.assertEqual(compacted["status"], "SUCCEEDED")
        self.assertNotIn("run_events", compacted)
        self.assertNotIn("graph", compacted)
        self.assertNotIn("results", compacted)
        self.assertEqual(len(compacted["proposal"]), 4000)
        self.assertEqual(len(compacted["content"]), 2000)

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "conversation-state.sqlite"
            store = ConversationStore(db_path)
            store.receive("chat:s1", "m1", "build app")
            store.transition("chat:s1", "m1", "RECEIVED", "INTERPRETED", decision={"kind": "task"})
            store.transition("chat:s1", "m1", "INTERPRETED", "APPLIED", result=raw)

            saved_rows = store.messages("chat:s1")
            stored_result = json.loads(saved_rows[0]["result"])
            self.assertNotIn("run_events", stored_result)
            self.assertNotIn("graph", stored_result)

            # Simulate pre-existing bloated rows written before slimming was added.
            bloated_result = json.dumps({"run_id": "b" * 32, "status": "SUCCEEDED", "run_events": ["huge"] * 500})
            bloated_event = json.dumps({"result": {"run_id": "b" * 32, "status": "SUCCEEDED", "run_events": ["q" * 50] * 200}})
            with sqlite3.connect(db_path) as conn:
                conn.execute(
                    "UPDATE conversation_inbox SET result=? WHERE conversation_id=? AND message_id=?",
                    (bloated_result, "chat:s1", "m1"),
                )
                conn.execute(
                    "INSERT INTO conversation_events(conversation_id,message_id,kind,payload,created) VALUES(?,?,?,?,?)",
                    ("chat:s1", "m1", "APPLIED", bloated_event, 1.0),
                )
                conn.commit()
            conn.close()

            summary = store.compact_database()
            self.assertGreaterEqual(summary["trimmed_inbox"], 1)
            self.assertGreaterEqual(summary["trimmed_events"], 1)
            conn = sqlite3.connect(db_path)
            try:
                res_after = json.loads(conn.execute("SELECT result FROM conversation_inbox WHERE message_id='m1'").fetchone()[0])
                ev_after = json.loads(conn.execute("SELECT payload FROM conversation_events ORDER BY seq DESC LIMIT 1").fetchone()[0])
            finally:
                conn.close()
            self.assertNotIn("run_events", res_after)
            self.assertNotIn("run_events", ev_after["result"])

    def test_cli_metrics_conversation_and_gradio_attachment(self):
        fake_metrics = {
            "conversation_id": "group:g1",
            "received_messages": 4,
            "routing_model_calls": 2,
            "avg_routing_seconds": 0.12,
            "clarification_turns": 1,
            "duplicate_blocks": 1,
            "recovery_attempts": 2,
            "recovery_succeeded": 2,
        }
        buf = io.StringIO()
        with patch.object(conversation_service, "interaction_metrics", return_value=fake_metrics):
            with redirect_stdout(buf):
                rc = cli_runs.handle_metrics(SimpleNamespace(run_id=None, conversation="group:g1"))
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        self.assertIn("group:g1", out)
        self.assertIn("0.12s", out)
        self.assertIn("2/2", out)

        with tempfile.TemporaryDirectory() as tmp:
            db = ConversationStore(Path(tmp) / "conversation-state.sqlite")
            state = {"version": 0, "current_run_id": "c" * 32, "deliveries": [{"delivery_id": "d1", "versions": ["c" * 32]}]}
            db.save("chat:sess1", state, 0)
            db.event("chat:sess1", "m1", "ROUTE_METRICS", {"seconds": 0.088, "model_calls": 1})
            with patch.object(conversation_service, "store", return_value=db):
                enriched = gradio_app._attach_interaction_metrics("c" * 32, {"total_elapsed_seconds": 12.3})
        self.assertIn("interaction_summary", enriched)
        self.assertIn("interaction", enriched)
        self.assertEqual(enriched["interaction"]["routing_model_calls"], 1)

    def test_natural_language_version_diff_and_rollback(self):
        self.assertEqual(app_controls.intent("对比 v2 和 v1 改了什么"), "diff")
        self.assertEqual(app_controls.intent("compare with previous version"), "diff")
        self.assertEqual(app_controls.intent("切回上一版部署"), "rollback")
        self.assertEqual(app_controls.intent("rollback to previous version"), "rollback")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ws1 = root / "runs" / ("1" * 32) / "workspace"
            ws2 = root / "runs" / ("2" * 32) / "workspace"
            ws1.mkdir(parents=True)
            ws2.mkdir(parents=True)
            (ws1 / "app.py").write_text("print('v1')\n", encoding="utf-8")
            (ws1 / "old.txt").write_text("legacy\n", encoding="utf-8")
            (ws2 / "app.py").write_text("print('v2')\nprint('dashboard')\n", encoding="utf-8")
            (ws2 / "new.md").write_text("# New\n", encoding="utf-8")

            resolved_ctx = {
                "source_run_id": "2" * 32,
                "versions": [
                    {"run_id": "1" * 32, "deployment_status": "STOPPED"},
                    {"run_id": "2" * 32, "deployment_status": "RUNNING"},
                ],
            }

            def fake_ws(rid):
                return ws1 if rid == "1" * 32 else ws2

            def fake_cp(rid):
                files = ["app.py", "old.txt"] if rid == "1" * 32 else ["app.py", "new.md"]
                return {"metadata": {"task": {"output_files": files}}}

            from src.application import deployments, runs
            with patch.object(delivery_view, "context", return_value=resolved_ctx), \
                 patch.object(runs, "get_run_workspace", side_effect=fake_ws), \
                 patch.object(runs, "read_run_checkpoint", side_effect=fake_cp):
                diff_zh = delivery_view.diff_versions("2" * 32, chinese=True)
                self.assertIn("11111111", diff_zh)
                self.assertIn("22222222", diff_zh)
                self.assertIn("new.md", diff_zh)
                self.assertIn("app.py", diff_zh)
                self.assertIn("old.txt", diff_zh)

            fake_started = {
                "run_id": "1" * 32,
                "status": "RUNNING",
                "url": "http://127.0.0.1:45123/",
                "feature_entries": [{"name": "Dashboard", "path": "/dashboard", "purpose": "Main view"}],
                "entry_verification": {
                    "success": True,
                    "features": [{"path": "/dashboard", "passed": True}],
                },
            }
            with patch.object(delivery_view, "context", return_value=resolved_ctx), \
                 patch.object(deployments, "status", return_value={"status": "RUNNING"}), \
                 patch.object(deployments, "stop") as mock_stop, \
                 patch.object(deployments, "start", return_value=fake_started) as mock_start:
                rb_zh = delivery_view.rollback_version("2" * 32, chinese=True)
                mock_stop.assert_called_once_with("2" * 32)
                mock_start.assert_called_once_with("1" * 32)
                self.assertIn("已切换回上一版本", rb_zh)
                self.assertIn("http://127.0.0.1:45123/", rb_zh)

            # Verify app_controls.respond routes diff & rollback
            with patch.object(delivery_view, "diff_versions", return_value="DIFF_OK") as mock_diff:
                self.assertEqual(app_controls.respond("对比两版差异", "2" * 32, action="diff"), "DIFF_OK")
                mock_diff.assert_called_once()
            with patch.object(delivery_view, "rollback_version", return_value="ROLLBACK_OK") as mock_rb:
                self.assertEqual(app_controls.respond("切回上一版", "2" * 32, action="rollback"), "ROLLBACK_OK")
                mock_rb.assert_called_once()

    def test_deepseek_sse_stream_complete_and_immediate_reply(self):
        client = DeepSeekClient(api_key="sk-test-1234", model="deepseek-chat")
        sse_lines = [
            'data: {"choices":[{"delta":{"content":"Hello"}}]}\n',
            "\n",
            'data: {"choices":[{"delta":{"content":" world"}}]}\n',
            'data: {"choices":[{"delta":{},"finish_reason":"stop"}],"usage":{"prompt_tokens":5,"completion_tokens":2,"total_tokens":7}}\n',
            "data: [DONE]\n",
        ]
        opener = _FakeOpener(sse_lines)
        client._opener = opener
        received = []
        text = client.stream_complete([{"role": "user", "content": "hi"}], on_chunk=received.append)
        self.assertEqual(text, "Hello world")
        self.assertEqual(received, ["Hello", " world"])
        sent_payload = json.loads(opener.requests[0][0].data.decode("utf-8"))
        self.assertTrue(sent_payload["stream"])

        # Empty stream raises ModelEmptyResponse
        client._opener = _FakeOpener(["data: [DONE]\n"])
        with self.assertRaises(ModelEmptyResponse):
            client.stream_complete([{"role": "user", "content": "hi"}])

        # Truncated stream raises ModelResponseTruncated
        client._opener = _FakeOpener([
            'data: {"choices":[{"delta":{"content":"cut"},"finish_reason":"length"}]}\n',
            "data: [DONE]\n",
        ])
        with self.assertRaises(ModelResponseTruncated):
            client.stream_complete([{"role": "user", "content": "hi"}])

        # immediate_reply routes answer/discuss via stream_complete when on_chunk or observe_stream is active
        class _StubClient:
            def __init__(self):
                self.stream_calls = 0
                self.complete_calls = 0

            def complete(self, messages):
                self.complete_calls += 1
                return "blocking-reply"

            def stream_complete(self, messages, on_chunk=None):
                self.stream_calls += 1
                for part in ("part1", "part2"):
                    if on_chunk:
                        on_chunk(part)
                return "part1part2"

        stub = _StubClient()
        decision = {"kind": "answer", "request": "What is SQLite?", "_reply_language": "en"}
        chunks = []
        reply = conversation_service.immediate_reply(decision, None, client=stub, on_chunk=chunks.append)
        self.assertEqual(reply, "part1part2")
        self.assertEqual(chunks, ["part1", "part2"])
        self.assertEqual(stub.stream_calls, 1)
        self.assertEqual(stub.complete_calls, 0)

        # observe_stream context manager also enables streaming without passing on_chunk explicitly
        ctx_chunks = []
        with conversation_service.observe_stream(ctx_chunks.append):
            reply2 = conversation_service.immediate_reply(decision, None, client=stub)
        self.assertEqual(reply2, "part1part2")
        self.assertEqual(ctx_chunks, ["part1", "part2"])
        self.assertEqual(stub.stream_calls, 2)

        # Without sink, falls back to complete()
        reply3 = conversation_service.immediate_reply(decision, None, client=stub)
        self.assertEqual(reply3, "blocking-reply")
        self.assertEqual(stub.complete_calls, 1)

    def test_live_collaboration_progress_markdown_and_verified_summary_stream(self):
        from src.application.conversation_facts import Fact
        from src.application.natural_reply import runtime_compose
        from src.orchestration.activity import ActivityEvent
        from src.ui.live_activity import LiveActivity

        feed = LiveActivity()
        feed.add(ActivityEvent("Planning subtasks", key="plan", state="succeeded", elapsed=2.4))
        feed.add(ActivityEvent("Running in Docker · test_app.py", key="docker", state="running"))
        feed.add(ActivityEvent("dev · Running Python · test_app.py", key="test", state="running"))
        md = feed.chat_progress_markdown("已收到，正在规划执行…")
        self.assertIn("**已收到，正在规划执行**", md)
        self.assertIn("✅ Planning subtasks *(2.4s)*", md)
        self.assertIn("⏳ dev · Running Python · test_app.py", md)
        self.assertNotIn("Running in Docker · test_app.py", md)
        self.assertNotIn("- ⏳", md)

        streamed = []
        facts = [Fact("done", "The application passed all verification checks cleanly.", "应用已通过全部独立验收。", "verdict")]
        with conversation_service.observe_stream(streamed.append):
            text = runtime_compose(facts, "zh", run_id=None, client=None)
        self.assertEqual("".join(streamed), text)
        self.assertGreaterEqual(len(streamed), 1)

    def test_request_pause_run_and_cli_pause_trigger_boundary_pause(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = ConversationStore(root / "runs" / "conversation-state.sqlite")
            run_id = "f" * 32
            from src.application import runs as app_runs
            with patch.object(app_runs, "PROJECT_ROOT", root), \
                 patch.object(conversation_service, "store", return_value=db):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = cli_runs.handle_pause(SimpleNamespace(run_id=run_id))
                self.assertEqual(rc, 0)
                self.assertIn("Pause requested", buf.getvalue())
                paused_ids = conversation_service.boundary_pause(run_id)
                self.assertEqual(len(paused_ids), 1)
                # Consuming once marks APPLIED so a second poll does not double-pause
                self.assertEqual(conversation_service.boundary_pause(run_id), [])


if __name__ == "__main__":
    unittest.main()
