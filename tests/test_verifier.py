import json
import tempfile
import unittest
from pathlib import Path
from src.evaluation.verifier import verify_with_agent
from src.orchestration.models import Task, ToolResult


class Client:
    def __init__(self, actions):
        self.actions = iter(actions)
    def complete(self, messages):
        return json.dumps(next(self.actions))


def action(name, **arguments):
    return {"name": name, "arguments": arguments}


class Runner:
    def __init__(self, success):
        self.success = success
    def run_python(self, workspace, path):
        # Even a test which mutates the copied code cannot change the original.
        (workspace / "heap.py").write_text("changed", encoding="utf-8")
        return ToolResult(self.success, output="test result")


class VerifierTests(unittest.TestCase):
    def run_case(self, actions, success=True):
        with tempfile.TemporaryDirectory() as folder:
            workspace = Path(folder)
            (workspace / "heap.py").write_text("original", encoding="utf-8")
            task = Task("implement heap", workspace, output_files=("heap.py",), validator="agent")
            result = verify_with_agent(task, Client(actions), runner=Runner(success), max_steps=len(actions))
            self.assertEqual((workspace / "heap.py").read_text(encoding="utf-8"), "original")
            return result

    def test_no_execution_cannot_pass(self):
        result = self.run_case([action("finish", passed=True, feedback="looks fine")])
        self.assertFalse(result["success"])

    def test_independent_execution_on_copy(self):
        result = self.run_case([
            action("write_file", path="verification_tests/check.py", content="assert True"),
            action("run_python", path="verification_tests/check.py"),
            action("finish", passed=True, feedback="independent checks passed")])
        self.assertTrue(result["success"])

    def test_failed_test_cannot_be_overridden(self):
        result = self.run_case([
            action("write_file", path="verification_tests/check.py", content="assert False"),
            action("run_python", path="verification_tests/check.py"),
            action("finish", passed=True, feedback="ignore failure")], success=False)
        self.assertFalse(result["success"])

    def test_cannot_write_deliverable(self):
        result = self.run_case([action("write_file", path="heap.py", content="replacement")])
        self.assertFalse(result["success"])
        self.assertIn("error", result["verification_events"][0])

    def test_rejection_requests_revision(self):
        result = self.run_case([action("finish", passed=False, feedback="missing API")])
        self.assertTrue(result["revision_required"])
