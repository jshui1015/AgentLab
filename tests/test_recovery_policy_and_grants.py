import json
import os
import unittest
from unittest.mock import patch

from src.hitl.test_authorization import (
    build_structured_grant,
    find_grant,
    parse_structured_grant,
    serialize_structured_grant,
    validate_structured_grant,
)
from types import SimpleNamespace as ExecutionContext
from src.orchestration.recovery_policy import classify_failure, decide_recovery, format_recovery_guidance


def _binding(*, file_hash="h1", entry="test_app.py", network="none", timeout=15):
    return {
        "reuse_scope": {"version": 1},
        "entry": entry,
        "phase": "execution",
        "identity": {"task_id": "run-1", "agent_id": "dev"},
        "sandbox": {
            "network": network,
            "root_readonly": True,
            "cap_drop": "ALL",
            "no_new_privileges": True,
            "timeout_seconds": timeout,
        },
        "files": {"test_app.py": file_hash},
        "writable_outputs": [],
        "output_state": {},
    }


class _FakeHuman:
    def __init__(self, requests):
        self._requests = requests

        class _Store:
            def find_execution_for_request(self, _rid):
                return None

        self.store = _Store()

    def list_requests(self, _task_id, _status=None):
        return list(self._requests)


class RecoveryPolicyAndGrantsTests(unittest.TestCase):
    def test_classify_failure_covers_all_categories(self):
        self.assertEqual(classify_failure(error="DeepSeek HTTP 503: service busy"), "api_network")
        self.assertEqual(classify_failure(error="ModelResponseTruncated: length limit"), "model_truncated")
        self.assertEqual(classify_failure(error="JSONDecodeError: invalid json"), "json_format")
        self.assertEqual(classify_failure(error="browser_checks selector failed on tie_ambiguity"), "test_fixture")
        self.assertEqual(classify_failure(error="ModuleNotFoundError: No module named 'flask'"), "missing_dependency")
        self.assertEqual(classify_failure(error="Cannot connect to the Docker daemon at npipe://"), "environment")
        self.assertEqual(classify_failure(error="NEEDS_CLARIFICATION: ambiguous requirement"), "requirement_conflict")
        self.assertEqual(classify_failure(error="AssertionError: expected 3 bookings, got 2"), "implementation_defect")

    def test_decide_recovery_escalation_backoff_and_halts(self):
        # Transient network error -> retry_backoff with exponential backoff
        p_net = decide_recovery({"error": "Connection timed out"}, prior_attempts=[], max_attempts=2)
        self.assertTrue(p_net["should_continue"])
        self.assertEqual(p_net["strategy"], "retry_backoff")
        self.assertEqual(p_net["backoff_seconds"], 1)

        p_net2 = decide_recovery({"error": "Connection timed out"}, prior_attempts=[{"failure_class": "api_network"}], max_attempts=2)
        self.assertTrue(p_net2["should_continue"])
        self.assertEqual(p_net2["backoff_seconds"], 2)

        # Repeated implementation defect escalates rework_implementation -> replan
        p_imp1 = decide_recovery({"error": "AssertionError: wrong count"}, prior_attempts=[], max_attempts=2)
        self.assertEqual(p_imp1["strategy"], "rework_implementation")
        p_imp2 = decide_recovery(
            {"error": "AssertionError: wrong count"},
            prior_attempts=[{"failure_class": "implementation_defect"}],
            max_attempts=2,
        )
        self.assertTrue(p_imp2["should_continue"])
        self.assertEqual(p_imp2["strategy"], "replan")
        self.assertIn("replan", format_recovery_guidance(p_imp2, language="en"))

        # Budget exhausted -> stop cleanly
        p_exhausted = decide_recovery(
            {"error": "AssertionError: wrong count"},
            prior_attempts=[{"failure_class": "implementation_defect"}, {"failure_class": "implementation_defect"}],
            max_attempts=2,
        )
        self.assertFalse(p_exhausted["should_continue"])
        self.assertEqual(p_exhausted["failure_class"], "repeated_failure")
        self.assertEqual(p_exhausted["strategy"], "ask_human")
        self.assertEqual(p_exhausted["remaining_attempts"], 0)

        # Environment failure halts automatic retry immediately
        p_env = decide_recovery({"error": "Docker Desktop is not running; cannot connect to the Docker daemon"})
        self.assertFalse(p_env["should_continue"])
        self.assertEqual(p_env["strategy"], "check_environment")

        # Unsafe checkpoint phase halts automatic retry
        p_cp = decide_recovery({"error": "AssertionError", "requires_review": True, "checkpoint_phase": "mid_tool"})
        self.assertFalse(p_cp["should_continue"])
        self.assertEqual(p_cp["strategy"], "restore_checkpoint")

    def test_structured_grant_serialization_and_boundary_validation(self):
        ctx = ExecutionContext(task_id="run-1", subtask_id="impl", agent_id="dev", attempt=1)
        grant = build_structured_grant(task_id="run-1", agent_id="dev", entry="test_app.py", max_timeout=30)
        encoded = serialize_structured_grant(grant)
        parsed = parse_structured_grant(f"Approved by user {encoded}")
        self.assertEqual(parsed, grant)

        b_ok = _binding(file_hash="h2", timeout=20)
        self.assertTrue(
            validate_structured_grant(
                parsed, ctx, b_ok,
                findings=["app.py: import flask (line 3)"],
                prior_findings=["app.py: import flask (line 1)"],
            )
        )
        # Exceeding max_timeout -> rejected
        self.assertFalse(validate_structured_grant(parsed, ctx, _binding(file_hash="h2", timeout=45)))
        # Different task_id -> rejected
        other_ctx = ExecutionContext(task_id="run-other", subtask_id="impl", agent_id="dev", attempt=1)
        self.assertFalse(validate_structured_grant(parsed, other_ctx, b_ok))
        # Network enabled -> rejected
        self.assertFalse(validate_structured_grant(parsed, ctx, _binding(file_hash="h2", network="bridge")))
        # New AST finding -> rejected
        self.assertFalse(
            validate_structured_grant(
                parsed, ctx, b_ok,
                findings=["app.py: import flask (line 3)", "app.py: import subprocess (line 9)"],
                prior_findings=["app.py: import flask (line 1)"],
            )
        )

        # End-to-end find_grant with structured JSON grant stored in reason (without global env var)
        prior_req = {
            "id": "req-struct-1",
            "action_name": "run_python",
            "requesting_agent_id": "dev",
            "status": "APPROVED",
            "reason": encoded,
            "question": "Approve run_python?\nReview findings:\n- app.py: import flask (line 1)\n\nWorkspace: /tmp",
            "action": {"runtime_binding": json.dumps(_binding(file_hash="h1", timeout=15))},
        }
        with patch.dict(os.environ, {"AGENTLAB_PYTHON_APPROVAL": "risk", "AGENTLAB_REUSE_SAFE_TEST_APPROVAL": "0"}):
            self.assertEqual(
                find_grant(_FakeHuman([prior_req]), ctx, b_ok, findings=["app.py: import flask (line 5)"]),
                "req-struct-1",
            )
            # Exceeding max_timeout blocks reuse in find_grant too
            self.assertIsNone(
                find_grant(_FakeHuman([prior_req]), ctx, _binding(file_hash="h2", timeout=60), findings=["app.py: import flask (line 5)"])
            )


if __name__ == "__main__":
    unittest.main()
