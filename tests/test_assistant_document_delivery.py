"""Regression tests for _document_delivery classification in src.application.assistant."""
import unittest

from src.application.assistant import _document_delivery


class TestDocumentDeliveryClassification(unittest.TestCase):
    def test_local_application_with_brief_instructions_not_marked_report_only(self):
        req = (
            "Please build a simple lost-and-found log. A simple local application is sufficient, "
            "and records must remain after the application restarts. Deliver the application, "
            "brief instructions for running it, and evidence that each rule works."
        )
        task = {
            "goal": f"Build the lost-and-found app.\nOriginal group message: {req}",
            "outputs": ["app.py", "test_app.py", "README.md", "EVIDENCE.md"],
        }
        out = _document_delivery(task)
        self.assertFalse(out["goal"].startswith("Report-only delivery. "))
        self.assertIn("app.py", out["outputs"])
        self.assertIn("test_app.py", out["outputs"])

    def test_genuine_policy_brief_still_marked_report_only(self):
        req = "Prepare a 400-word policy brief summarizing the mock clinic cost materials."
        task = {
            "goal": f"Write the clinic briefing.\nOriginal group message: {req}",
            "outputs": ["briefing.md", "check_helper.py"],
        }
        out = _document_delivery(task)
        self.assertTrue(out["goal"].startswith("Report-only delivery. "))
        self.assertEqual(out["outputs"], ["briefing.md"])


if __name__ == "__main__":
    unittest.main()
