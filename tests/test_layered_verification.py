import io
import unittest
from contextlib import redirect_stdout

from src.cli.formatting import print_status, show_run_result
from src.evaluation.layered_verification import classify_task_type, evaluate_layers
from src.evaluation.validation_summary import summarize
from src.ui.gradio_app import _status_badge


class LayeredVerificationTests(unittest.TestCase):
    def test_domain_classification_covers_all_six_task_types(self):
        self.assertEqual(classify_task_type(["app.py", "templates/index.html"], "Build a Flask booking web app"), "web_app")
        self.assertEqual(
            classify_task_type(
                ["deck.html"], "Semiconductor outlook presentation",
                artifacts={"deck.html": '<div class="slide active">1</div><div class="slide">2</div>'},
            ),
            "html_slides",
        )
        self.assertEqual(classify_task_type(["report.md", "sources.md"], "Semiconductor equity valuation & fund report"), "investment_report")
        self.assertEqual(classify_task_type(["briefing.md", "sources.md"], "Draft press news briefing"), "newsroom_research")
        self.assertEqual(classify_task_type(["metrics.csv", "summary.json"], "Monthly sales data analysis"), "data_analysis")
        self.assertEqual(classify_task_type(["result.txt"], "Normalize text input"), "file_processing")

    def test_web_app_browser_only_is_verification_passed_and_requires_independent_l4_for_delivery_ready(self):
        browser_only_results = {
            "impl": {
                "execution": {"events": [{"action": "run_python", "success": True}]},
            },
            "qa": {
                "browser_acceptance": {
                    "success": True,
                    "steps": [{"name": "home", "passed": True}],
                }
            },
        }
        # L3 browser_acceptance alone MUST NOT satisfy L4 independent_scoring -> VERIFICATION_PASSED, not DELIVERY_READY
        summary_no_l4 = summarize(
            browser_only_results,
            "SUCCEEDED",
            output_files=["app.py", "test_app.py"],
            goal="Build a Flask booking web app",
            delivery_integrity={"success": True, "defects": [], "checked_files": ["app.py", "test_app.py"]},
            artifacts={"app.py": "print('ok')", "test_app.py": "assert True"},
        )
        self.assertEqual(summary_no_l4["task_type"], "web_app")
        self.assertEqual(summary_no_l4["layers"]["structural"]["status"], "PASSED")
        self.assertEqual(summary_no_l4["layers"]["execution"]["status"], "PASSED")
        self.assertEqual(summary_no_l4["layers"]["behavioral"]["status"], "PASSED")
        self.assertEqual(summary_no_l4["layers"]["independent_scoring"]["status"], "UNVERIFIED")
        self.assertEqual(summary_no_l4["delivery_status"], "VERIFICATION_PASSED")
        self.assertEqual(summary_no_l4["verification_gaps"], ["independent_scoring:UNVERIFIED"])

        # Adding an independent L4 external_acceptance suite promotes to DELIVERY_READY
        full_results = {
            **browser_only_results,
            "qa": {
                **browser_only_results["qa"],
                "external_acceptance": {
                    "success": True,
                    "cases": [{"name": "waitlist_promote", "passed": True}, {"name": "restart_persist", "passed": True}],
                },
            },
        }
        summary_full = summarize(
            full_results,
            "SUCCEEDED",
            output_files=["app.py", "test_app.py"],
            goal="Build a Flask booking web app",
            delivery_integrity={"success": True, "defects": [], "checked_files": ["app.py", "test_app.py"]},
            artifacts={"app.py": "print('ok')", "test_app.py": "assert True"},
        )
        self.assertEqual(summary_full["layers"]["independent_scoring"]["status"], "PASSED")
        self.assertEqual(summary_full["delivery_status"], "DELIVERY_READY")
        self.assertEqual(summary_full["verification_gaps"], [])

    def test_document_with_review_but_no_external_oracle_is_verification_passed(self):
        results = {"qa": {"document_review": {"success": True}}}
        artifacts = {
            "sources.md": "- [S1] Official earnings release\n",
            "report.md": "Revenue grew 14% [S1].\n",
        }
        res = evaluate_layers(
            results, "SUCCEEDED",
            output_files=["report.md", "sources.md"],
            goal="Draft news briefing with citations",
            delivery_integrity={"success": True, "defects": [], "checked_files": ["report.md", "sources.md"]},
            artifacts=artifacts,
        )
        self.assertEqual(res["task_type"], "newsroom_research")
        self.assertEqual(res["layers"]["structural"]["status"], "PASSED")
        self.assertEqual(res["layers"]["execution"]["status"], "SKIPPED")
        self.assertEqual(res["layers"]["behavioral"]["status"], "PASSED")
        self.assertEqual(res["layers"]["independent_scoring"]["status"], "UNVERIFIED")
        self.assertEqual(res["delivery_status"], "VERIFICATION_PASSED")

    def test_orphan_citation_fails_behavioral_layer_even_when_workflow_succeeded(self):
        results = {"qa": {"document_review": {"success": True}}}
        artifacts = {
            "sources.md": "- [S1] Official earnings release\n",
            "report.md": "Revenue grew 14% [S1] and margin expanded [S9].\n",
        }
        res = evaluate_layers(
            results, "SUCCEEDED",
            output_files=["report.md", "sources.md"],
            goal="Semiconductor investment report",
            delivery_integrity={"success": True, "defects": [], "checked_files": ["report.md", "sources.md"]},
            artifacts=artifacts,
        )
        self.assertEqual(res["layers"]["behavioral"]["status"], "FAILED")
        self.assertEqual(res["delivery_status"], "FAILED")

    def test_partially_verified_and_execution_succeeded_and_objective_mismatch(self):
        # Code executed & structural passed, but browser behavioral check never ran -> PARTIALLY_VERIFIED
        partial = evaluate_layers(
            {"impl": {"execution": {"events": [{"action": "run_python", "success": True}]}}},
            "SUCCEEDED",
            output_files=["app.py"],
            goal="Build a Flask web app",
            delivery_integrity={"success": True, "defects": [], "checked_files": ["app.py"]},
            artifacts={"app.py": "print('ok')"},
        )
        self.assertEqual(partial["delivery_status"], "PARTIALLY_VERIFIED")

        # Only workflow SUCCEEDED with no verification checks passed -> EXECUTION_SUCCEEDED
        exec_only = evaluate_layers(
            {},
            "SUCCEEDED",
            output_files=["notes.md"],
            goal="Write notes",
            artifacts={"notes.md": "hello"},
        )
        self.assertEqual(exec_only["delivery_status"], "EXECUTION_SUCCEEDED")

        # Workflow SUCCEEDED but objective oracle failed (e.g. memory-ab false accept) -> FAILED
        mismatch = evaluate_layers(
            {},
            "SUCCEEDED",
            output_files=["result.txt"],
            goal="Write exactly one JSON object in result.txt",
            delivery_integrity={"success": True, "defects": [], "checked_files": ["result.txt"]},
            artifacts={"result.txt": '{"count": 3}'},
            objective_grade={"exact_match": False, "field_score": 0.5},
        )
        self.assertEqual(mismatch["layers"]["independent_scoring"]["status"], "FAILED")
        self.assertEqual(mismatch["delivery_status"], "FAILED")

    def test_invalid_json_and_csv_fail_structural_layer(self):
        bad_json = evaluate_layers(
            {}, "SUCCEEDED",
            output_files=["out.json"],
            artifacts={"out.json": "{broken json"},
        )
        self.assertEqual(bad_json["layers"]["structural"]["status"], "FAILED")
        self.assertEqual(bad_json["delivery_status"], "FAILED")

        bad_csv = evaluate_layers(
            {}, "SUCCEEDED",
            output_files=["out.csv"],
            artifacts={"out.csv": "a,b,c\n1,2\n"},
        )
        self.assertEqual(bad_csv["layers"]["structural"]["status"], "FAILED")
        self.assertEqual(bad_csv["delivery_status"], "FAILED")

    def test_cli_formatting_and_gradio_badge_surface_delivery_status(self):
        vs = summarize(
            {"impl": {"execution": {"events": [{"action": "run_python", "success": True}]}}},
            "SUCCEEDED",
            output_files=["app.py"],
            goal="Build a Flask web app",
            delivery_integrity={"success": True, "defects": [], "checked_files": ["app.py"]},
            artifacts={"app.py": "print('ok')"},
        )
        buf = io.StringIO()
        with redirect_stdout(buf):
            show_run_result({"run_id": "a" * 32, "status": "SUCCEEDED", "workspace": "/tmp", "validation_summary": vs})
            print_status({
                "run_id": "a" * 32, "status": "SUCCEEDED", "delivery_status": vs["delivery_status"],
                "validation_summary": vs, "checkpoint_phase": "safe", "can_resume": False,
                "workspace": "/tmp", "subtasks": [], "requires_review": False,
            })
        out = buf.getvalue()
        self.assertIn("Delivery status: PARTIALLY_VERIFIED", out)
        self.assertIn("L1 structural=PASSED", out)
        self.assertIn("L2 execution=PASSED", out)

        badge_ready = _status_badge("SUCCEEDED", False, "DELIVERY_READY")
        self.assertIn("Delivery ready", badge_ready)
        badge_partial = _status_badge("SUCCEEDED", False, "PARTIALLY_VERIFIED")
        self.assertIn("Partially verified", badge_partial)
        self.assertIn("task-state--warn", badge_partial)

    def test_l4_rejects_contradictory_success_with_failed_cases_and_empty_json(self):
        # Contradictory evidence: success=True while 0/1 cases passed -> MUST FAIL
        contradictory = evaluate_layers(
            {"qa": {"external_acceptance": {"success": True, "cases": [{"passed": False}]}}},
            "SUCCEEDED",
            output_files=["app.py"],
            goal="Build app",
            delivery_integrity={"success": True, "defects": [], "checked_files": ["app.py"]},
            artifacts={"app.py": "print('ok')"},
        )
        self.assertEqual(contradictory["layers"]["independent_scoring"]["status"], "FAILED")
        self.assertEqual(contradictory["delivery_status"], "FAILED")

        # Empty JSON object '{}' MUST fail L1 structural and MUST NOT pass L4 independent_scoring
        empty_json = evaluate_layers(
            {},
            "SUCCEEDED",
            output_files=["result.txt"],
            goal="Write exactly one JSON object in result.txt",
            delivery_integrity={"success": True, "defects": [], "checked_files": ["result.txt"]},
            artifacts={"result.txt": "{}"},
        )
        self.assertEqual(empty_json["layers"]["structural"]["status"], "FAILED")
        self.assertEqual(empty_json["layers"]["independent_scoring"]["status"], "UNVERIFIED")
        self.assertEqual(empty_json["delivery_status"], "FAILED")

        # Non-empty valid JSON object passes L1 structural only, while L4 remains UNVERIFIED without an oracle
        valid_json = evaluate_layers(
            {},
            "SUCCEEDED",
            output_files=["result.txt"],
            goal="Write exactly one JSON object in result.txt",
            delivery_integrity={"success": True, "defects": [], "checked_files": ["result.txt"]},
            artifacts={"result.txt": '{"total": 42}'},
        )
        self.assertEqual(valid_json["layers"]["structural"]["status"], "PASSED")
        self.assertEqual(valid_json["layers"]["independent_scoring"]["status"], "UNVERIFIED")

        # Malformed case entry (e.g. null inside cases) MUST be UNVERIFIED, never silently dropped to PASSED (1/1)
        malformed = evaluate_layers(
            {"qa": {"external_acceptance": {"success": True, "cases": [{"passed": True}, None]}}},
            "SUCCEEDED",
            output_files=["app.py"],
            goal="Build app",
            delivery_integrity={"success": True, "defects": [], "checked_files": ["app.py"]},
            artifacts={"app.py": "print('ok')"},
        )
        self.assertEqual(malformed["layers"]["independent_scoring"]["status"], "UNVERIFIED")
        self.assertNotEqual(malformed["delivery_status"], "DELIVERY_READY")

        # Malformed details=None MUST NOT raise AttributeError; degrades cleanly to UNVERIFIED
        null_details = summarize(
            {"qa": {"external_acceptance": {"success": True, "details": None}}},
            "SUCCEEDED",
            output_files=["app.py"],
            goal="Build app",
            delivery_integrity={"success": True, "defects": [], "checked_files": ["app.py"]},
            artifacts={"app.py": "print('ok')"},
        )
        self.assertEqual(null_details["layers"]["independent_scoring"]["status"], "UNVERIFIED")
        self.assertEqual(null_details["artifact_validation"], "UNVERIFIED")


if __name__ == "__main__":
    unittest.main()
