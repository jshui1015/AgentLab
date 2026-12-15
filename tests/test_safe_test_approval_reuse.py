import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from src.hitl.test_authorization import find_grant


def _binding(*, entry="test_app.py", file_hash="h1", network="none", writable=(), image="sha256:img"):
    return {
        "reuse_scope": {"version": 1},
        "entry": entry,
        "phase": "coder",
        "files": {entry: file_hash, "app.py": file_hash},
        "writable_outputs": list(writable),
        "output_state": {},
        "identity": {"task_id": "task-1", "agent_id": "dev"},
        "sandbox": {
            "network": network,
            "root_readonly": True,
            "cap_drop": "ALL",
            "no_new_privileges": True,
            "image": image,
        },
    }


def _human(requests):
    return SimpleNamespace(
        list_requests=lambda task_id, status=None: requests,
        store=SimpleNamespace(find_execution_for_request=lambda rid: None),
    )


class SafeTestApprovalReuseTests(unittest.TestCase):
    def setUp(self):
        self.ctx = SimpleNamespace(task_id="task-1", agent_id="dev")
        self.prior_req = {
            "id": "req-approved-1",
            "action_name": "run_python",
            "requesting_agent_id": "dev",
            "status": "APPROVED",
            "action": {"runtime_binding": json.dumps(_binding(file_hash="h1"))},
            "question": (
                "This Python execution requires approval for test_app.py.\n\n"
                "Review findings:\n- app.py：Import requires review: flask (line 5)\n\n"
                "Approval scope: ..."
            ),
        }

    def test_disabled_by_default_requires_new_approval_on_file_edit(self):
        with patch.dict(os.environ, {"AGENTLAB_PYTHON_APPROVAL": "risk"}, clear=False):
            os.environ.pop("AGENTLAB_REUSE_SAFE_TEST_APPROVAL", None)
            grant = find_grant(
                _human([self.prior_req]), self.ctx, _binding(file_hash="h2"),
                findings=["app.py：Import requires review: flask (line 7)"],
            )
        self.assertIsNone(grant)

    def test_opt_in_reuses_grant_when_findings_unchanged_after_edit(self):
        with patch.dict(os.environ, {"AGENTLAB_PYTHON_APPROVAL": "risk", "AGENTLAB_REUSE_SAFE_TEST_APPROVAL": "1"}):
            grant = find_grant(
                _human([self.prior_req]), self.ctx, _binding(file_hash="h2"),
                findings=["app.py：Import requires review: flask (line 9)"],
            )
        self.assertEqual(grant, "req-approved-1")

    def test_opt_in_blocks_reuse_when_new_risky_finding_added(self):
        with patch.dict(os.environ, {"AGENTLAB_PYTHON_APPROVAL": "risk", "AGENTLAB_REUSE_SAFE_TEST_APPROVAL": "1"}):
            grant = find_grant(
                _human([self.prior_req]), self.ctx, _binding(file_hash="h2"),
                findings=[
                    "app.py：Import requires review: flask (line 5)",
                    "app.py：Import requires review: subprocess (line 10)",
                ],
            )
        self.assertIsNone(grant)

    def test_opt_in_blocks_reuse_on_sandbox_or_entry_or_rejection_change(self):
        with patch.dict(os.environ, {"AGENTLAB_PYTHON_APPROVAL": "risk", "AGENTLAB_REUSE_SAFE_TEST_APPROVAL": "1"}):
            # Network enabled -> blocked
            self.assertIsNone(find_grant(_human([self.prior_req]), self.ctx, _binding(file_hash="h2", network="bridge")))
            # Writable output -> blocked
            self.assertIsNone(find_grant(_human([self.prior_req]), self.ctx, _binding(file_hash="h2", writable=["out.txt"])))
            # Different entry -> blocked
            self.assertIsNone(find_grant(_human([self.prior_req]), self.ctx, _binding(file_hash="h2", entry="test_other.py")))
            # Non-test entry -> blocked
            self.assertIsNone(find_grant(_human([self.prior_req]), self.ctx, _binding(file_hash="h2", entry="app.py")))
            # Later rejection revokes reuse -> blocked
            rejected = {**self.prior_req, "id": "req-rej", "status": "REJECTED"}
            self.assertIsNone(find_grant(_human([self.prior_req, rejected]), self.ctx, _binding(file_hash="h2")))

    def test_per_request_ui_checkbox_enables_reuse_without_global_env_var(self):
        opted_in = {**self.prior_req, "id": "req-ui", "reason": "[reuse_safe_tests]"}
        with patch.dict(os.environ, {"AGENTLAB_PYTHON_APPROVAL": "risk", "AGENTLAB_REUSE_SAFE_TEST_APPROVAL": "0"}):
            self.assertEqual(
                find_grant(
                    _human([opted_in]),
                    self.ctx,
                    _binding(file_hash="h2"),
                    findings=["app.py：Import requires review: flask (line 9)"],
                ),
                "req-ui",
            )
            # Still blocks if a new AST finding appears
            self.assertIsNone(
                find_grant(
                    _human([opted_in]),
                    self.ctx,
                    _binding(file_hash="h2"),
                    findings=[
                        "app.py：Import requires review: flask (line 9)",
                        "app.py：Import requires review: subprocess (line 12)",
                    ],
                )
            )


if __name__ == "__main__":
    unittest.main()
