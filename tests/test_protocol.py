import json
import unittest
from pathlib import Path

from src.orchestration.models import (
    Action, Conversation, HumanRequest, RunEvent, SubTask, Task,
    TaskStatus, ToolResult, VerificationResult, to_record,
)


class ProtocolTests(unittest.TestCase):
    def test_existing_constructors_remain_compatible(self):
        task = Task("goal", Path("workspace"))
        self.assertEqual(task.status, "PENDING")
        task.status = "RUNNING"
        self.assertEqual(task.status, TaskStatus.RUNNING)
        self.assertEqual(Action("finish").arguments, {})
        self.assertEqual(ToolResult(True).elapsed, 0)

    def test_private_chat_cannot_have_three_members(self):
        with self.assertRaises(ValueError):
            Conversation(("human", "coder", "researcher"), kind="direct")
        with self.assertRaises(ValueError):
            Conversation(("coder", "coder"))

    def test_approval_requires_concrete_action(self):
        with self.assertRaises(ValueError):
            HumanRequest("task", "coder", "push?", kind="approval")
        request = HumanRequest("task", "coder", "push?", kind="approval",
                               action=Action("git_push", {"remote": "origin"}))
        self.assertEqual(to_record(request)["action"]["name"], "git_push")

    def test_reject_invalid_verifier_score(self):
        for score in (-1, 2, float("nan")):
            with self.assertRaises(ValueError):
                VerificationResult("task", "verifier", True, "ok", score=score)

    def test_json_records_preserve_links_and_independent_defaults(self):
        task = Task("goal", Path("workspace"))
        subtask = SubTask(task.id, "write report", ("report exists",))
        event = RunEvent(task.id, "task.created", "supervisor",
                         subtask_id=subtask.id, data={"task": to_record(task)})
        record = json.loads(json.dumps(to_record(event)))
        self.assertEqual(record["subtask_id"], subtask.id)
        self.assertEqual(record["data"]["task"]["workspace"], "workspace")
        self.assertEqual(record["schema_version"], "1.0")
        self.assertIsNot(event.data, RunEvent(task.id, "test", "coder").data)
