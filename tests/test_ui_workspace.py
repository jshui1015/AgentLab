import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.application.workspace import workspace_view


class WorkspaceViewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.run_id = "a" * 32
        component = hashlib.sha256(b"code").hexdigest()
        self.work = self.root / "workspaces" / self.run_id / component / "attempt_2" / "coder" / "work"
        self.work.mkdir(parents=True)
        self.saved = {"metadata": {"task": {"output_files": ["main.py"]}}, "nodes": [{
            "id": "code", "assigned_agent_id": "coder", "attempt_count": 2,
            "output_files": ["main.py", "../private.txt"],
        }]}
        self.requests = []
        patchers = [
            patch("src.application.workspace.runs.get_run_workspace", return_value=self.root),
            patch("src.application.workspace.runs.read_run_checkpoint", side_effect=lambda *a, **k: self.saved),
            patch("src.application.workspace.human_requests.list_requests", side_effect=lambda *a: self.requests),
        ]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_current_attempt_and_delivered_files(self):
        (self.work / "main.py").write_text("draft", encoding="utf-8")
        (self.work / "unlisted.py").write_text("private", encoding="utf-8")
        (self.work.parent / "private.txt").write_text("private", encoding="utf-8")
        choices, selection, text, _ = workspace_view(self.run_id)
        self.assertEqual(choices, [("Draft · main.py · code", selection)])
        self.assertEqual(text, "draft")

        (self.root / "main.py").write_text("final", encoding="utf-8")
        self.saved["timing"] = {"status": "SUCCEEDED", "finished_at": "2026-11-14"}
        choices, current, text, _ = workspace_view(self.run_id, selection)
        self.assertEqual(choices, [("Verified · main.py", current)])
        self.assertEqual(text, "final")

    def test_pending_preview_uses_bound_contents_after_live_file_changes(self):
        (self.work / "main.py").write_text("edited", encoding="utf-8")
        self.requests.append({"id": "request", "subtask_id": "code", "action_name": "run_python", "action": {
            "runtime_binding": json.dumps({"workspace": str(self.work), "entry": "main.py", "manifest": [{
                "path": "main.py", "sha256": hashlib.sha256(b"original").hexdigest(),
            }], "code_previews": {"main.py": {"content": "original", "truncated": False}}}),
        }})
        choices, selection, text, _ = workspace_view(self.run_id)
        self.assertEqual(choices, [("Pending approval · main.py · code", selection)])
        self.assertEqual(text, "original")

    def test_planning_and_empty_runs(self):
        self.saved = None
        self.assertEqual(workspace_view(self.run_id), ([], None, "", "Preparing the task."))
        self.assertEqual(workspace_view(""), ([], None, "", ""))
