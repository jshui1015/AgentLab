import unittest
from unittest.mock import patch
from src.application.task_protocol import normalize_task_entries

class TaskProtocolTests(unittest.TestCase):
    def task(self):
        return {"name":"demo", "goal":"Build a web application", "outputs":["app.py"],
                "feature_entries":[{"name":"Home", "path":"/", "purpose":"Use application", "visible_text":"Home"}]}

    def test_normalization_is_recorded_and_preserves_requirement(self):
        task=self.task(); audit=[]
        with patch("src.llm.protocol_evidence.save") as save:
            normalize_task_entries(task,audit)
        self.assertEqual(task["feature_entries"][0]["visible_text"],["Home"])
        self.assertEqual(task["outputs"],["app.py"])
        self.assertEqual(audit[0]["before"][0]["visible_text"],"Home")
        save.assert_called_once()

    def test_invalid_ownership_preserved_for_planner_correction(self):
        task=self.task(); task["feature_entries"][0]["implementation_files"]=["missing.py"]
        with self.assertRaisesRegex(ValueError,"non-output"):
            normalize_task_entries(task)
        self.assertEqual(task["feature_entries"][0]["implementation_files"],["missing.py"])

    def test_dynamic_routes_not_silently_rewritten(self):
        task=self.task(); task["feature_entries"][0]["path"]="/rooms/%3Cint%3Aid%3E"
        with self.assertRaisesRegex(ValueError,"concrete"):
            normalize_task_entries(task)
