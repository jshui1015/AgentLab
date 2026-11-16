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
    def execution_config(self):
        return {"image":"fake-image", "network":"none", "timeout":30}
    def run_snapshot(self, workspace, path, output_root, outputs):
        return self.run_python(workspace,path)
    def run_python(self, workspace, path):
        # Even a test which mutates the copied code cannot change the original.
        (workspace / "heap.py").write_text("changed", encoding="utf-8")
        return ToolResult(self.success, output="test result")


class VerifierTests(unittest.TestCase):
    def run_case(self, actions, success=True, goal="implement heap"):
        with tempfile.TemporaryDirectory() as folder:
            workspace = Path(folder)
            (workspace / "heap.py").write_text("original", encoding="utf-8")
            task = Task(goal, workspace, output_files=("heap.py",), validator="agent")
            client=Client(actions);runner=Runner(success)
            result = verify_with_agent(task, client, runner=runner, max_steps=len(actions))
            while result.get("status")=="WAITING_APPROVAL":
                from src.hitl.service import HumanApprovalService
                from src.hitl.store import ApprovalStore
                service=HumanApprovalService(ApprovalStore(Path(result["continuation"]["workspace"]).parent/"approval.sqlite"))
                service.decide_approval(task.id,result["request_id"],"approve")
                result=verify_with_agent(task,client,runner=runner,max_steps=len(actions),continuation=result["continuation"])
            self.assertEqual((workspace / "heap.py").read_text(encoding="utf-8"), "original")
            return result

    def test_failed_verdict_records_only_declared_delivery_paths(self):
        defect = {"command": "heap --count 2", "expected": "exit 0",
                  "actual": "unknown flag", "files": ["heap.py"]}
        result = self.run_case([
            action("finish", passed=False, feedback="wrong flag",
                   defects=[{**defect, "files": ["../unrelated.py"]}]),
            action("finish", passed=False, feedback="wrong flag", defects=[defect]),
        ])
        self.assertFalse(result["success"])
        self.assertTrue(result["revision_required"])
        self.assertEqual(result["defects"], [defect])

    def test_no_execution_cannot_pass(self):
        result = self.run_case([action("finish", passed=True, feedback="looks fine")])
        self.assertFalse(result["success"])

    def test_risky_verifier_test_is_returned_for_revision_without_approval(self):
        from unittest.mock import patch

        path = "verification_tests/check.py"
        with patch.dict("os.environ", {"AGENTLAB_PYTHON_APPROVAL": "risk"}):
            result = self.run_case([
                action("write_file", path=path, content='assert getattr(object(), "__class__")'),
                action("run_python", path=path),
                action("write_file", path=path, content="assert True"),
                action("run_python", path=path),
                action("finish", passed=True, feedback="independent checks passed"),
            ], goal="实现堆")
        executions = [event for event in result["verification_events"] if event.get("action") == "run_python"]
        self.assertTrue(result["success"])
        self.assertEqual([event["status"] for event in executions], ["REVISE_TEST", "SUCCEEDED"])
        self.assertTrue(all(event["request_id"] is None for event in executions))
        self.assertIn("getattr", executions[0]["result"]["error"])

    def test_generated_unittest_command_is_not_a_cli_requirement(self):
        path = "verification_tests/check.py"
        result = self.run_case([
            action("write_file", path=path, content="import subprocess"),
            action("write_file", path=path, content="assert True"),
            action("run_python", path=path),
            action("finish", passed=True, feedback="independent checks passed"),
        ], goal="验收条件：python -m unittest 全部通过\n本轮用户原始请求：实现最小堆")
        self.assertTrue(result["success"])
        self.assertIn("loadTestsFromModule", result["verification_events"][0]["error"])
        self.assertIsNone(result["verification_events"][-1]["request_id"])

    def test_explicit_cli_requirement_still_uses_approval(self):
        path = "verification_tests/check.py"
        result = self.run_case([
            action("write_file", path=path, content="from subprocess import run"),
            action("run_python", path=path),
            action("finish", passed=True, feedback="CLI checks passed"),
        ], goal="实现最小堆\n本轮用户原始请求：实现最小堆命令行程序")
        self.assertTrue(result["success"])
        self.assertIsNotNone(result["verification_events"][-1]["request_id"])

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

class VerifierProtocolTests(unittest.TestCase):
    def test_truncated_review_retries_before_executing_an_action(self):
        from src.llm.hkgai import HKGAIResponseTruncated

        class TruncatedClient:
            def complete_json(self, messages):
                raise HKGAIResponseTruncated("截断")

            def retry_truncated_json(self, messages):
                return json.dumps(action("finish", passed=True, feedback="报告已核对"))

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "report.md").write_text("report", encoding="utf-8")
            task = Task("写报告", root, output_files=("report.md",), validator="agent")
            result = verify_with_agent(task, TruncatedClient(), max_steps=1)
            self.assertTrue(result["success"])
            self.assertIn("response_retry", result["verification_events"][0])

    def test_document_review_receives_originals_and_human_answer_without_docker(self):
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            (root/'sales.txt').write_text('文具 7\n图书 7')
            (root/'report.md').write_text('图书 7\n文具 7')
            client=Mock()
            client.complete.return_value=json.dumps(action('finish',passed=True,feedback='核对输入与用户排序回答一致'))
            runner=Mock()
            task=Task('统计',root,input_files=('sales.txt',),output_files=('report.md',),validator='agent')
            evidence={'execution':{'events':[{'action':'request_clarification','status':'ANSWERED',
                'request_id':'id','arguments':{'question':'并列如何排序'},'result':{'output':'按名称升序'}}]}}
            result=verify_with_agent(task,client,evidence,runner=runner)
            self.assertTrue(result['success'])
            prompts=str(client.complete.call_args)
            self.assertIn('按名称升序',prompts)
            self.assertIn('文具 7',prompts)
            runner.run_python.assert_not_called()

    def test_invalid_json_stops_after_two_repairs(self):
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'report.md').write_text('report')
            client=Mock();client.complete.return_value='```json invalid'
            result=verify_with_agent(Task('review',root,output_files=('report.md',)),client)
            self.assertFalse(result['success'])
            self.assertEqual(client.complete.call_count,3)

    def test_model_connection_failure_not_retried(self):
        from unittest.mock import Mock
        from src.llm.deepseek import ModelAPIError
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'report.md').write_text('report')
            client=Mock();client.complete.side_effect=ModelAPIError('timeout')
            result=verify_with_agent(Task('review',root,output_files=('report.md',)),client)
            self.assertFalse(result['success'])
            self.assertEqual(client.complete.call_count,1)
