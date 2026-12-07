import json
import os
import tempfile
import unittest
from pathlib import Path
from src.evaluation.verifier import verify_with_agent
from src.llm.deepseek import ModelBudgetExceeded
from src.orchestration.models import Task, ToolResult


class Client:
    def __init__(self, actions):
        self.actions = iter(actions)
        self.last = None
    def complete(self, messages):
        self.last = next(self.actions, self.last)
        return json.dumps(self.last)


def action(name, **arguments):
    return {"name": name, "arguments": arguments}


class Runner:
    def __init__(self, success, output="test result"):
        self.success = success
        self.output = output
    def execution_config(self):
        return {"image":"fake-image", "network":"none", "timeout":30}
    def run_snapshot(self, workspace, path, output_root, outputs):
        return self.run_python(workspace,path)
    def run_python(self, workspace, path):
        # Even a test which mutates the copied code cannot change the original.
        (workspace / "heap.py").write_text("changed", encoding="utf-8")
        return ToolResult(self.success, output=self.output)


class VerifierTests(unittest.TestCase):
    def test_local_model_budget_stop_does_not_request_artifact_revision(self):
        class BudgetStoppedClient:
            def complete(self, messages):
                raise ModelBudgetExceeded("Local request budget exhausted; no API request sent")

        with tempfile.TemporaryDirectory() as folder:
            workspace = Path(folder)
            (workspace / "report.md").write_text("# Report\n", encoding="utf-8")
            task = Task("Verify the report", workspace, output_files=("report.md",))
            result = verify_with_agent(task, BudgetStoppedClient(), runner=Runner(True))
        self.assertFalse(result["success"])
        self.assertFalse(result["revision_required"])
        self.assertEqual(result["failure_kind"], "local_budget")
        self.assertEqual(result["verification_events"][-1]["failure_kind"], "local_budget")
        self.assertIn("no API request sent", result["feedback"])

    def run_case(self, actions, success=True, goal="implement heap", *, max_steps=None, output="test result", workspace_alias=False):
        with tempfile.TemporaryDirectory() as folder:
            workspace = Path(folder)
            if workspace_alias:
                actual = workspace / "actual"
                actual.mkdir()
                alias = workspace / "alias"
                alias.symlink_to(actual.resolve(), target_is_directory=True)
                workspace = alias
            (workspace / "heap.py").write_text("original", encoding="utf-8")
            task = Task(goal, workspace, output_files=("heap.py",), validator="agent")
            client=Client(actions);runner=Runner(success, output)
            budget = len(actions) if max_steps is None else max_steps
            result = verify_with_agent(task, client, runner=runner, max_steps=budget)
            while result.get("status")=="WAITING_APPROVAL":
                from src.hitl.service import HumanApprovalService
                from src.hitl.store import ApprovalStore
                service=HumanApprovalService(ApprovalStore(Path(result["continuation"]["workspace"]).parent/"approval.sqlite"))
                service.decide_approval(task.id,result["request_id"],"approve")
                result=verify_with_agent(task,client,runner=runner,max_steps=budget,continuation=result["continuation"])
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

    def test_local_defect_may_name_only_an_authorized_graph_input(self):
        defect = {"command": "Check startup", "expected": "Has startup entry point",
                  "actual": "Missing entry point", "files": ["app.py"]}
        with tempfile.TemporaryDirectory() as folder:
            workspace = Path(folder)
            for path in ("README.md", "app.py", "user_input.md"):
                (workspace / path).write_text("Fixture", encoding="utf-8")
            task = Task("Check the usage guide", workspace, input_files=("app.py", "user_input.md"),
                        output_files=("README.md",))
            result = verify_with_agent(task, Client([
                action("finish", passed=False, feedback="wrong file",
                       defects=[{**defect, "files": ["user_input.md"]}]),
                action("finish", passed=False, feedback="upstream defect", defects=[defect]),
            ]), upstream_revision_files=("app.py",))
            self.assertEqual(result["defects"], [defect])
            self.assertIn("可返工文件", result["verification_events"][0]["error"])

    def test_extra_coverage_cannot_discard_a_valid_defect_without_ledger(self):
        defect = {"command": "GET /book", "expected": "HTTP 200",
                  "actual": "TemplateNotFound: book.html", "files": ["heap.py"]}
        result = self.run_case([action("finish", passed=False, feedback="Missing runtime template",
                                       defects=[defect], requirement_coverage=[])])
        self.assertTrue(result["revision_required"])
        self.assertEqual(result["defects"], [defect])

    def test_no_execution_cannot_pass(self):
        result = self.run_case([action("finish", passed=True, feedback="looks fine")])
        self.assertFalse(result["success"])

    def test_invalid_application_source_requests_revision_before_model_or_docker(self):
        with tempfile.TemporaryDirectory() as folder:
            workspace = Path(folder)
            (workspace / "app.py").write_text("def invalid(:\n", encoding="utf-8")
            task = Task("Build an app", workspace, output_files=("app.py",))
            result = verify_with_agent(task, Client([]), runner=Runner(True))
            self.assertTrue(result["revision_required"])
            self.assertEqual(result["defects"][0]["files"], ["app.py"])
            self.assertIn("line 1", result["defects"][0]["actual"])
            self.assertEqual(result["verification_events"], [])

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

    @unittest.skipUnless(os.name == "posix", "requires directory symlinks")
    def test_independent_execution_accepts_a_symlinked_workspace(self):
        result = self.run_case([
            action("write_file", path="verification_tests/check.py", content="assert True"),
            action("run_python", path="verification_tests/check.py"),
            action("finish", passed=True, feedback="Independent checks passed."),
        ], workspace_alias=True)
        self.assertTrue(result["success"])

    def test_finish_is_available_after_the_last_tool_and_rejects_further_tools(self):
        result = self.run_case([
            action("write_file", path="verification_tests/check.py", content="assert True"),
            action("run_python", path="verification_tests/check.py"),
            action("write_file", path="verification_tests/unneeded.py", content="assert True"),
            action("finish", passed=True, feedback="Independent test passed."),
        ], max_steps=2)
        self.assertTrue(result["success"])
        self.assertEqual([entry.get("action") for entry in result["verification_events"]],
                         ["write_file", "run_python", None])
        self.assertIn("只允许提交 finish", result["verification_events"][2]["error"])

    def test_zero_test_process_does_not_support_a_passing_verdict(self):
        result = self.run_case([
            action("write_file", path="verification_tests/check.py", content="pass"),
            action("run_python", path="verification_tests/check.py"),
            action("finish", passed=True, feedback="The process exited with zero."),
        ], max_steps=2, output="Ran 0 tests in 0.000s\n\nNO TESTS RAN")
        self.assertFalse(result["success"])
        self.assertFalse(result["verification_events"][1]["result"]["success"])

    def test_empty_imported_suite_then_real_tests_can_pass(self):
        result = self.run_case([
            action("write_file", path="verification_tests/check.py", content="assert True"),
            action("run_python", path="verification_tests/check.py"),
            action("finish", passed=True, feedback="The independent suite passed."),
        ], max_steps=2, output="Ran 0 tests in 0.000s\n\nNO TESTS RAN\nRan 10 tests in 0.349s\n\nOK")
        self.assertTrue(result["success"])

    def test_failed_suite_is_not_hidden_by_a_later_success(self):
        result = self.run_case([
            action("write_file", path="verification_tests/check.py", content="assert True"),
            action("run_python", path="verification_tests/check.py"),
            action("finish", passed=True, feedback="The last suite passed."),
        ], max_steps=2, output="Ran 0 tests\nNO TESTS RAN\nFAIL: earlier\nFAILED (failures=1)\nRan 10 tests\nOK")
        self.assertFalse(result["success"])

    def test_failed_test_cannot_be_overridden(self):
        result = self.run_case([
            action("write_file", path="verification_tests/check.py", content="assert False"),
            action("run_python", path="verification_tests/check.py"),
            action("finish", passed=True, feedback="ignore failure")], success=False)
        self.assertFalse(result["success"])

    def test_failed_test_cannot_be_retried_under_a_new_filename(self):
        defect = {"command": "dashboard metric test", "expected": "active bookings exclude cancellations",
                  "actual": "cancelled booking included", "files": ["heap.py"]}
        result = self.run_case([
            action("write_file", path="verification_tests/check.py", content="assert False"),
            action("run_python", path="verification_tests/check.py"),
            action("write_file", path="verification_tests/check2.py", content="assert False"),
            action("finish", passed=False, feedback="The product metric is incorrect.", defects=[defect]),
        ], success=False)
        self.assertFalse(result["success"])
        self.assertTrue(result["revision_required"])
        self.assertEqual(result["defects"], [defect])
        blocked_write = next(event for event in result["verification_events"]
                             if event.get("action") == "write_file" and
                             event.get("arguments", {}).get("path") == "verification_tests/check2.py")
        self.assertFalse(blocked_write["result"]["success"])
        self.assertIn("禁止通过新文件名", blocked_write["result"]["error"])

    def test_cannot_write_deliverable(self):
        result = self.run_case([action("write_file", path="heap.py", content="replacement")])
        self.assertFalse(result["success"])
        self.assertIn("error", result["verification_events"][0])

    def test_rejection_requests_revision(self):
        result = self.run_case([action("finish", passed=False, feedback="missing API")])
        self.assertTrue(result["revision_required"])

class VerifierProtocolTests(unittest.TestCase):
    def test_final_verifier_checks_original_request_and_requires_critical_coverage(self):
        from unittest.mock import Mock

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "report.md").write_text("The booking system shares reservations.", encoding="utf-8")
            requirement = {
                "id": "R1",
                "requirement": "Bookings are shared across the team.",
                "origin": "user_request",
                "source_quote": "team booking",
                "critical": True,
                "acceptance_criteria": ["Reservations are shared across the team."],
                "material_assumption": False,
            }
            task = Task(
                "Create a single-browser booking demo",
                root,
                output_files=("report.md",),
                validator="agent",
                original_user_request="Create a team booking system.",
                requirement_tracking=True,
                requirement_ledger=(requirement,),
            )
            response = action(
                "finish",
                passed=True,
                feedback="The shared-booking behavior is evidenced.",
                requirement_coverage=[{
                    "id": "R1",
                    "status": "passed",
                    "evidence": "The report states reservations are shared across the team.",
                    "files": ["report.md"],
                }],
            )
            client = Mock()
            client.complete.return_value = json.dumps(response)

            result = verify_with_agent(task, client, max_steps=1)

            self.assertTrue(result["success"])
            self.assertIn("Create a team booking system.", str(client.complete.call_args))
            self.assertIn("Create a single-browser booking demo", str(client.complete.call_args))

    def test_critical_requirement_cannot_pass_with_failed_coverage(self):
        from unittest.mock import Mock

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "report.md").write_text("Only local browser storage is used.", encoding="utf-8")
            requirement = {
                "id": "R1",
                "requirement": "Bookings are shared across the team.",
                "origin": "user_request",
                "source_quote": "team booking",
                "critical": True,
                "acceptance_criteria": ["Reservations are shared across the team."],
                "material_assumption": False,
            }
            task = Task(
                "Create a team booking system.",
                root,
                output_files=("report.md",),
                validator="agent",
                original_user_request="Create a team booking system.",
                requirement_tracking=True,
                requirement_ledger=(requirement,),
            )
            client = Mock()
            client.complete.return_value = json.dumps(action(
                "finish",
                passed=True,
                feedback="Everything passed.",
                requirement_coverage=[{
                    "id": "R1",
                    "status": "failed",
                    "evidence": "The report describes local browser storage only.",
                    "files": ["report.md"],
                }],
            ))

            result = verify_with_agent(task, client, max_steps=1)

            self.assertFalse(result["success"])
            self.assertIn("关键用户需求未全部通过", result["verification_events"][-1]["error"])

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
