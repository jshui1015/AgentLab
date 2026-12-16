import json
import tempfile
import unittest
from pathlib import Path

from src.evaluation.verifier import verify_with_agent
from src.orchestration.models import Task, ToolResult


class Client:
    def __init__(self, actions):
        self.actions = iter(actions)
        self.last = None

    def complete(self, messages):
        self.last = next(self.actions, self.last)
        return json.dumps(self.last)


class Runner:
    def execution_config(self):
        return {"image": "fake-image", "network": "none", "timeout": 30}

    def run_snapshot(self, workspace, path, output_root, outputs):
        return self.run_python(workspace, path)

    def run_python(self, workspace, path):
        return ToolResult(True, output="Ran 1 test in 0.001s\n\nOK")


def action(name, **arguments):
    return {"name": name, "arguments": arguments}


class VerifierMissingEntryTests(unittest.TestCase):
    def test_write_after_missing_test_entry_is_treated_as_initial_creation(self):
        test_path = "verification_tests/test_result.py"
        with tempfile.TemporaryDirectory() as folder:
            workspace = Path(folder)
            (workspace / "heap.py").write_text("original", encoding="utf-8")
            task = Task("implement heap", workspace, output_files=("heap.py",), validator="agent")
            client = Client([
                action("run_python", path=test_path),
                action("write_file", path=test_path, content="assert True"),
                action("run_python", path=test_path),
                action("finish", passed=True, feedback="Independent verification passed."),
            ])
            result = verify_with_agent(task, client, runner=Runner(), max_steps=4)
            while result.get("status") == "WAITING_APPROVAL":
                from src.hitl.service import HumanApprovalService
                from src.hitl.store import ApprovalStore
                service = HumanApprovalService(
                    ApprovalStore(Path(result["continuation"]["workspace"]).parent / "approval.sqlite")
                )
                service.decide_approval(task.id, result["request_id"], "approve")
                result = verify_with_agent(
                    task, client, runner=Runner(), max_steps=4,
                    continuation=result["continuation"],
                )
            self.assertTrue(result["success"], result)
            self.assertFalse(result["verification_events"][0]["result"]["success"])
            self.assertEqual(result["verification_events"][1]["action"], "write_file")
            self.assertTrue(result["verification_events"][2]["result"]["success"])


if __name__ == "__main__":
    unittest.main()
