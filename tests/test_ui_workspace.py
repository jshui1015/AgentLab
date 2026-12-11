import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.application.workspace import pending_code, workspace_view
from src.ui.gradio_app import _display_history, _group_history, _is_server_template, _present_run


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

    def test_snapshot_content_is_only_read_on_demand(self):
        code = "assert True"
        request = {"action_name": "run_python", "action": {"runtime_binding": json.dumps({
            "workspace": str(self.work), "entry": "main.py",
            "manifest": [{"path": "main.py", "sha256": hashlib.sha256(code.encode()).hexdigest()}],
            "code_previews": {"main.py": {"content": code}},
        })}}
        with patch("src.application.workspace._read", side_effect=AssertionError):
            self.assertEqual(pending_code(self.run_id, request, load_content=False), (["main.py"], "main.py", ""))
        self.assertEqual(pending_code(self.run_id, request), (["main.py"], "main.py", code))


class GradioPresentationTests(unittest.TestCase):
    def test_template_is_not_treated_as_standalone_html(self):
        self.assertTrue(_is_server_template("templates/index.html", "<p>Booking</p>"))
        self.assertTrue(_is_server_template("index.html", "{% extends 'base.html' %}"))
        self.assertFalse(_is_server_template("slides.html", "<html><h1>Slides</h1></html>"))

    def test_new_group_task_does_not_reuse_the_previous_panel_or_emit_internal_receipts(self):
        run = "a" * 32
        group = {"id": "group", "conversation_id": "conversation"}
        records = [
            {"id": "first", "kind": "task_request", "sender_id": "human:user", "task_id": "group", "content": "First task"},
            {"id": "first:QUEUED", "kind": "task_receipt", "sender_id": "lead", "task_id": run,
             "content": "QUEUED · Task request saved."},
            {"id": "first:SUCCEEDED", "kind": "task_receipt", "sender_id": "lead", "task_id": run,
             "content": f"SUCCEEDED · Run {run}. Deliverables: app.py"},
            {"id": "second", "kind": "task_request", "sender_id": "human:user", "task_id": "group", "content": "Second task"},
            {"id": "second:NEEDS_CLARIFICATION", "kind": "task_receipt", "sender_id": "lead", "task_id": "new",
             "content": "NEEDS_CLARIFICATION · What date range?"},
        ]
        with patch("src.ui.gradio_app.messaging.list_visible_messages", return_value=records):
            history, active = _group_history(group)
        self.assertEqual(active, "")
        display = _display_history(history)
        self.assertEqual([item["content"] for item in display],
                         ["First task", f"**Completed**\n\nRun {run}\n\n**Deliverables**\n\n- app.py",
                          "Second task", "What date range?"])
        self.assertNotIn("_run_id", display[1])
        self.assertEqual(_present_run(history, run, "**Verified**")[1]["content"], "**Verified**")


    def test_group_history_uses_each_run_status_when_receipts_are_stale(self):
        first, second = "a" * 32, "b" * 32
        group = {"id": "group", "conversation_id": "conversation"}
        records = [
            {"id": request, "kind": "task_request", "sender_id": "human:user",
             "task_id": "group", "content": request}
            if is_request else
            {"id": request + ":WAITING_APPROVAL", "kind": "task_receipt", "sender_id": "lead",
             "task_id": run, "content": "WAITING_APPROVAL · Review requested"}
            for request, run in [("first", first), ("second", second)]
            for is_request in (True, False)
        ]
        states = {first: {"status": "SUCCEEDED"}, second: {"status": "WAITING_APPROVAL"}}
        with (patch("src.ui.gradio_app.messaging.list_visible_messages", return_value=records),
              patch("src.ui.gradio_app.runs.get_run_status", side_effect=states.__getitem__),
              patch("src.ui.gradio_app.delivered_files", return_value={"app.py": None})):
            history, active = _group_history(group)
        self.assertEqual(active, second)
        self.assertEqual([item["content"] for item in _display_history(history)],
                         ["first", "**Completed**\n\nVerified\n\n**Deliverables**\n\n- app.py",
                          "second", "**Awaiting approval**\n\nReview requested"])

    def test_display_history_upgrades_stale_waiting_approval_after_run_succeeds(self):
        run = "c" * 32
        stale_history = [
            {"role": "user", "content": "Build a workshop registration system"},
            {"role": "assistant", "_run_id": run,
             "content": f"**Awaiting approval**\n\nRun {run}. See requests --run-id {run}."},
        ]
        with (patch("src.ui.gradio_app.runs.get_run_status", return_value={"status": "SUCCEEDED"}),
              patch("src.ui.gradio_app.runs.read_run_checkpoint", side_effect=FileNotFoundError),
              patch("src.ui.gradio_app.delivered_files", return_value={"app.py": None}),
              patch("src.application.app_controls.append_delivery", side_effect=lambda msg, rid: msg + "\n\n[Workshops](http://127.0.0.1:44692/)")):
            displayed = _display_history(stale_history)
        self.assertNotIn("Awaiting approval", displayed[1]["content"])
        self.assertIn("**Completed**", displayed[1]["content"])
        self.assertIn("- app.py", displayed[1]["content"])
        self.assertIn("http://127.0.0.1:44692/", displayed[1]["content"])
