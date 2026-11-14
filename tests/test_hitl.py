import tempfile
import unittest
from pathlib import Path

from src.hitl.service import (
    ApprovalMismatch,
    ExecutionContext,
    HumanApprovalService,
)
from src.hitl.store import ApprovalStore
from src.orchestration.models import Action


class HitlTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="agentlab-hitl-")
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / "approval.sqlite"
        self.service = HumanApprovalService(ApprovalStore(self.db))
        self.context = ExecutionContext("task-1", "coder", "subtask-1", attempt=2)

    def test_clarification_answer_is_saved_and_idempotent(self):
        request = self.service.request_clarification(self.context, "请给出输出格式")
        self.assertEqual(request["status"], "PENDING")
        answered = self.service.answer_request("task-1", request["id"], "Markdown")
        self.assertEqual(answered["status"], "ANSWERED")
        self.assertEqual(answered["response"], "Markdown")
        self.assertEqual(
            self.service.answer_request("task-1", request["id"], "Markdown")["response"],
            "Markdown",
        )
        with self.assertRaises(ValueError):
            self.service.answer_request("task-1", request["id"], "TXT")

    def test_approval_binds_exact_action_and_round(self):
        action = Action("git_push", {"remote": "origin", "branch": "main"})
        request = self.service.request_approval(self.context, action)
        again = self.service.request_approval(self.context, action)
        self.assertEqual(request["id"], again["id"])
        self.assertEqual(len(self.service.list_requests("task-1")), 1)

        approved = self.service.decide_approval("task-1", request["id"], "approve", "checked")
        self.assertEqual(approved["status"], "APPROVED")
        self.assertEqual(
            self.service.decide_approval("task-1", request["id"], "approve", "checked")["status"],
            "APPROVED",
        )
        self.assertEqual(self.service.assert_approved(self.context, action, request["id"])["id"],
                         request["id"])

        with self.assertRaises(ApprovalMismatch):
            self.service.assert_approved(
                self.context,
                Action("git_push", {"remote": "origin", "branch": "release"}),
                request["id"],
            )
        with self.assertRaises(ApprovalMismatch):
            self.service.assert_approved(
                ExecutionContext("task-1", "coder", "subtask-1", attempt=3),
                action,
                request["id"],
            )
        with self.assertRaises(ValueError):
            self.service.decide_approval("task-1", request["id"], "reject")

    def test_rejected_approval_remains_rejected(self):
        action = Action("delete_file", {"path": "result.md"})
        request = self.service.request_approval(self.context, action)
        rejected = self.service.decide_approval("task-1", request["id"], "reject", "not safe")
        self.assertEqual(rejected["status"], "REJECTED")
        self.assertEqual(rejected["reason"], "not safe")
        with self.assertRaises(Exception):
            self.service.assert_approved(self.context, action, request["id"])

    def test_request_survives_store_reopen(self):
        request = self.service.request_clarification(self.context, "哪个文件？")
        reopened = HumanApprovalService(ApprovalStore(self.db))
        loaded = reopened.get_request("task-1", request["id"])
        self.assertEqual(loaded["question"], "哪个文件？")
        self.assertEqual(loaded["status"], "PENDING")


if __name__ == "__main__":
    unittest.main()
