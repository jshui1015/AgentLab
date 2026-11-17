import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from src.application.assistant import validate_task
from src.evaluation.verifier import verify_with_agent
from src.orchestration.models import Task
from src.tools.files import FileTools


class DeliveryQualityTests(unittest.TestCase):
    def test_report_checker_is_internal_unless_requested(self):
        from src.application.assistant import _document_delivery

        goal = "Calculate allocations and create allocation_check.py.\nOriginal group message: "
        spec = {"goal": goal + "Deliver a report and verify that the amounts sum to HKD 1,000,000.",
                "outputs": ["proposal.md", "allocation_check.py"]}
        self.assertEqual(_document_delivery(spec)["outputs"], ["proposal.md"])
        spec["goal"] += " Also include a runnable validation script."
        self.assertEqual(_document_delivery(spec)["outputs"], spec["outputs"])
        spec["goal"] = goal + "Deliver a report and include allocation_check.py."
        self.assertEqual(_document_delivery(spec)["outputs"], spec["outputs"])

    def test_report_only_drops_unrequested_python_even_with_arbitrary_name(self):
        from src.application.assistant import _document_delivery

        outputs = ["proposal.md", "proposal_calculations.py", "support.py"]
        spec = {"goal": "Generated goal.\nOriginal group message: Deliver the English proposal and include the allocation checks in the report.",
                "outputs": outputs}
        self.assertEqual(_document_delivery(spec)["outputs"], ["proposal.md"])
        self.assertTrue(_document_delivery(spec)["goal"].startswith("Report-only delivery. "))
        execute = {**spec, "goal": "Goal.\nOriginal group message: Run the existing calculation script and deliver a Markdown report."}
        delivery = _document_delivery(execute)
        self.assertEqual(delivery["outputs"], ["proposal.md"])
        self.assertFalse(delivery["goal"].startswith("Report-only delivery. "))
        spec["goal"] += " Also provide proposal_calculations.py."
        self.assertEqual(_document_delivery(spec)["outputs"], ["proposal.md", "proposal_calculations.py"])
        spec["goal"] = "Generated goal.\nOriginal group message: Implement a program and write a report about how to use it."
        self.assertEqual(_document_delivery(spec)["outputs"], outputs)

    def test_wrong_declared_totals_require_revision_before_model_review(self):
        report = """| Category | Allocation |
| --- | ---: |
| Equities | 52.0% |
| Bonds | 32.0% |
| Real assets | 9.0% |
| Cash | 10.0% |
| **Total** | **100.0%** |
"""
        with tempfile.TemporaryDirectory() as folder:
            workspace = Path(folder)
            (workspace / "proposal.md").write_text(report, encoding="utf-8")
            client = Mock()
            result = verify_with_agent(
                Task("Prepare a simulated allocation", workspace, output_files=("proposal.md",)),
                client,
            )
        self.assertFalse(result["success"])
        self.assertTrue(result["revision_required"])
        self.assertEqual(result["defects"][0]["files"], ["proposal.md"])
        self.assertIn("103.0%", result["defects"][0]["actual"])
        client.complete.assert_not_called()

    def test_requested_html_is_declared_and_cannot_be_replaced_by_generator(self):
        spec = dict(name="slides", goal="Deliver it as HTML slides that can be opened in a browser.",
                    inputs={}, outputs=["generate.py"], validator="agent")
        validate_task(spec)
        self.assertEqual(spec["outputs"], ["generate.py", "presentation.html"])
        with tempfile.TemporaryDirectory() as folder:
            workspace = Path(folder)
            files = FileTools(workspace)
            self.assertTrue(files.write_file("generate.py", "print('slides')").success)
            result = verify_with_agent(
                Task(spec["goal"], workspace, output_files=tuple(spec["outputs"])),
                Mock(),
            )
            self.assertTrue(result["revision_required"])
            self.assertIn("presentation.html", result["feedback"])
            self.assertTrue(files.write_file("presentation.html", "<html><body>Slides</body></html>").success)

    def test_document_verifier_accepts_a_documented_evidence_gap(self):
        import json

        with tempfile.TemporaryDirectory() as folder:
            workspace = Path(folder)
            (workspace / "sources.md").write_text(
                "Relevant fetched evidence is summarized here. No controlled comparison of current model "
                "generations was found; this remains unresolved.\n",
                encoding="utf-8",
            )
            (workspace / "report.md").write_text(
                "The evidence supports a limited conclusion about the tested tools. It does not establish "
                "how performance changes across current model generations.\n",
                encoding="utf-8",
            )
            client = Mock()
            client.complete.return_value = json.dumps({
                "name": "finish",
                "arguments": {"passed": True, "feedback": "The core question is answered and the gap is explicit."},
            })
            task = Task(
                "Fact-check detector reliability and report remaining uncertainty.",
                workspace,
                input_files=("sources.md",),
                output_files=("report.md",),
            )
            result = verify_with_agent(task, client, evidence={
                "original_goal": task.goal,
                "research_handoff": "A documented evidence gap on a subclaim is acceptable when the core question is addressed.",
            })

        self.assertTrue(result["success"], result)
        prompt = client.complete.call_args.args[0][0]["content"]
        self.assertIn("缺少可靠证据不自动构成失败", prompt)
        self.assertIn("不要因可选子议题没有检索到结果而要求补出结论", prompt)

    def test_group_task_prompt_does_not_turn_unverified_topics_into_requirements(self):
        import json
        from unittest.mock import patch

        from src.application import group_tasks

        client = Mock()
        client.complete_json.return_value = json.dumps({
            "kind": "task",
            "needs_research": True,
            "task": {
                "name": "detector_fact_check",
                "goal": "Investigate the claim and write a fact-check article with remaining uncertainty.",
                "inputs": {},
                "outputs": ["article.md"],
                "validator": "agent",
            },
        })
        request = (
            "Please investigate whether AI-writing detectors can reliably determine if a student's assignment "
            "was written by AI, and produce a fact-check article explaining the evidence and uncertainty."
        )
        with patch.object(group_tasks.chat, "_client", return_value=client), \
                patch.object(group_tasks.assistant, "_save_task", return_value="task.json"):
            task_path, clarification = group_tasks._task_for_goal(request)

        self.assertEqual(task_path, "task.json")
        self.assertIsNone(clarification)
        prompt = client.complete_json.call_args.args[0][0]["content"]
        self.assertIn("questions to assess, not results to prove", prompt)
        self.assertIn("Do not add unrequested subtopics or a predetermined conclusion", prompt)
