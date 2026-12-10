import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from src.application import assistant, chat, group_tasks, messaging, runs
from src.llm.deepseek import ModelAPIError


class FakeRouter:
    def history(self, actor, conversation_id):
        return ()


class RouteFailureBehaviorTests(unittest.TestCase):
    def test_group_launch_auto_surfaces_real_error_without_persisting(self):
        err = ModelAPIError("DeepSeek 连接失败或超时，请检查网络后重试")
        saved = {"metadata": {"group_launches": {}}}
        with patch.object(messaging, "_require_cli_actor"), \
                patch.object(runs, "read_run_checkpoint", return_value=saved), \
                patch.object(messaging, "_restore_router", return_value=FakeRouter()), \
                patch.object(group_tasks, "_group", return_value=SimpleNamespace(member_ids=("human:user", "lead"))), \
                patch.object(messaging, "edit_router") as edit_router, \
                patch("src.application.app_controls.route_request", side_effect=err):
            result = group_tasks._launch_auto(
                "group-run-1", "human:user", "conv-1",
                "Build an investment proposal", "msg-1",
            )

        self.assertEqual(result["status"], "ROUTE_UNAVAILABLE")
        self.assertEqual(result["error"], str(err))
        self.assertIn("DeepSeek 连接失败或超时", result["content"])
        self.assertNotIn("app operation", result["content"].lower())
        edit_router.assert_not_called()

    def test_group_launch_auto_chinese_message_surfaces_real_error(self):
        with patch.object(messaging, "_require_cli_actor"), \
                patch.object(runs, "read_run_checkpoint", return_value={"metadata": {}}), \
                patch.object(messaging, "_restore_router", return_value=FakeRouter()), \
                patch.object(group_tasks, "_group", return_value=SimpleNamespace(member_ids=("human:user", "lead"))), \
                patch("src.application.app_controls.route_request", side_effect=OSError("connection refused")):
            result = group_tasks._launch_auto(
                "group-run-1", "human:user", "conv-1",
                "帮我制定模拟投资方案", "msg-2",
            )

        self.assertEqual(result["status"], "ROUTE_UNAVAILABLE")
        self.assertEqual(result["error"], "connection refused")
        self.assertIn("connection refused", result["content"])
        self.assertNotIn("应用控制意图", result["content"])

    def test_assistant_reply_surfaces_real_error_instead_of_app_control(self):
        err = ModelAPIError("DeepSeek 连接失败或超时，请检查网络后重试")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.object(chat, "PROJECT_ROOT", root), \
                    patch.object(runs, "PROJECT_ROOT", root), \
                    patch.object(chat, "_client", return_value=SimpleNamespace()), \
                    patch("src.application.app_controls.route_request", side_effect=err):
                session = assistant.create_assistant()
                reply = session.reply("帮我查一下今天天气")

        self.assertIn("DeepSeek 连接失败或超时", reply)
        self.assertNotIn("应用控制意图", reply)

    def test_group_resume_passes_route_target_run_over_earlier_succeeded_app(self):
        # When Task 1 succeeded (current_app) and Task 2 failed (route['target_run']),
        # resuming in group chat must pass Task 2's failed run_id to immediate_reply,
        # not Task 1's succeeded run_id.
        receipt = SimpleNamespace(
            id="r1", kind="task_receipt", task_id="1" * 32, sender_id="lead",
            content="SUCCEEDED · Task 1 completed",
        )
        saved = {
            "metadata": {
                "scenario_roles": {"lead": {"role": "supervisor"}},
                "group_launches": {
                    "m1": {"origin": {"conversation_id": "conv-1", "child_run_id": "1" * 32, "coordinator": "lead"}},
                },
            }
        }
        router = SimpleNamespace(
            history=lambda actor, conv: (receipt,),
            send=lambda *a, **k: None,
        )
        fake_route = {
            "kind": "resume", "action": "none", "target": "current",
            "target_run": "2" * 32, "answers_pending": False, "question": "",
            "request": "Please retry Task 2",
        }
        captured = {}

        def fake_immediate_reply(decision, active_run, **kwargs):
            captured["active_run"] = active_run
            decision["_execution_result"] = {"run_id": "3" * 32, "status": "SUCCEEDED"}
            return "A linked new attempt was created."

        from contextlib import contextmanager
        @contextmanager
        def fake_edit(run_id):
            yield saved, router

        with patch.object(messaging, "_require_cli_actor"), \
                patch.object(runs, "read_run_checkpoint", return_value=saved), \
                patch.object(messaging, "_restore_router", return_value=router), \
                patch.object(messaging, "edit_router", side_effect=fake_edit), \
                patch.object(group_tasks, "_group", return_value=SimpleNamespace(member_ids=("human:user", "lead"))), \
                patch("src.application.app_controls.task_context", return_value={"status": "SUCCEEDED", "active": False}), \
                patch("src.application.app_controls.route_request", return_value=fake_route), \
                patch("src.application.conversation_service.immediate_reply", side_effect=fake_immediate_reply), \
                patch("src.application.conversation_service.record_result"):
            result = group_tasks._launch_auto(
                "group-run-1", "human:user", "conv-1",
                "Please retry Task 2", "msg-retry",
            )

        self.assertEqual(captured["active_run"], "2" * 32)
        self.assertEqual(result["run_id"], "3" * 32)
        self.assertEqual(result["status"], "SUCCEEDED")


if __name__ == "__main__":
    unittest.main()
