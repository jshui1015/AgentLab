import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from src.application import app_controls, chat, deployments, local_files, preflight, run_review, runs, traces
from src.application.conversation_presenter import task_result
from src.orchestration.checkpoints import CheckpointStore
from src.orchestration.run_events import wait_metrics
from src.ui import local_controls, team_panel


class RunReviewTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        self.run = "a" * 32
        self.root = base / "runs" / self.run
        self.root.mkdir(parents=True)
        for module in (runs, chat):
            p = patch.object(module, "PROJECT_ROOT", base)
            p.start()
            self.addCleanup(p.stop)
        self.output = self.root / "result.txt"
        self.output.write_text("final")
        self.saved = dict(version=1, task_id=self.run, phase="safe", nodes=[], revisions=0, results={},
                          metadata={"task": dict(output_files=["result.txt"], input_files=["input.txt"])})
        CheckpointStore(self.root / "checkpoint.sqlite").save(self.saved)
        self.graph = dict(status="SUCCEEDED", task_id=self.run, subtasks=[], revision_count=0, results={},
                          output_sha256={"result.txt": hashlib.sha256(b"final").hexdigest()},
                          validation_summary=dict(delivery_status="VERIFICATION_PASSED", layers={}))
        self.persist()

    def persist(self):
        (self.root / "graph.json").write_text(json.dumps(self.graph))

    def test_overlapping_requests_and_pauses(self):
        def at(n):
            return f"2026-01-01T00:00:{n:02d}+00:00"
        def event(n, kind, key):
            return dict(created_at=at(n), event_type=kind, data={"request_id": key, "message_id": key})
        events = [event(0, "human.requested", "a"), event(5, "human.requested", "b"),
                  event(8, "conversation.paused", "a"), event(10, "human.resolved", "a"),
                  event(15, "human.resolved", "b")]
        self.assertEqual(wait_metrics(events, at(18)), dict(human_wait_elapsed_seconds=18, human_request_seconds_sum=20))
        events.append(event(14, "conversation.resumed", "a"))
        self.assertEqual(wait_metrics(events, at(20))["human_wait_elapsed_seconds"], 15)

    def test_failed_verification_propagates_to_trace_chat_and_deployment(self):
        self.graph["validation_summary"]["delivery_status"] = "FAILED"
        self.persist()
        snapshot = runs.get_run_status(self.run)
        self.assertEqual(traces.get_run_trace(self.run)["validation_summary"], snapshot["validation_summary"])
        snapshot["deployment"] = dict(status="RUNNING", kind="static", url="http://127.0.0.1:8000/")
        text = task_result(snapshot, ["result.txt"])
        self.assertIn("verification failed", text)
        self.assertNotIn("http://", text)
        self.assertNotIn("Completed:", text)
        with patch.object(deployments, "_docker") as docker:
            self.assertEqual(deployments.automatic(self.run)["status"], "NOT_DEPLOYED")
            with self.assertRaises(ValueError):
                deployments.start(self.run)
            docker.assert_not_called()

    def test_homepage_only_and_feature_evidence(self):
        state = dict(status="RUNNING", kind="static", url="http://127.0.0.1:8000/")
        result = dict(status="SUCCEEDED", deployment=state)
        self.assertIn("Application home", task_result(result))
        self.assertNotIn(state["url"], task_result(result, task={"feature_entries": [{"path": "/"}]}))
        state["entry_verification"] = {"success": False}
        self.assertNotIn(state["url"], app_controls.delivery_text(state))
        state.update(url="https://example.org", entry_verification={"success": True})
        self.assertIsNone(app_controls.access_status(state))

    def test_mac_reveal_is_local_and_manifest_scoped(self):
        key = json.dumps([self.run, "Verified", "", "", "result.txt"])
        with patch.object(local_files.sys, "platform", "darwin"), patch.object(local_files.subprocess, "Popen") as popen:
            local_files.reveal_delivery(self.run, key, client_host="::1")
            popen.assert_called_once_with(["/usr/bin/open", "-R", str(self.output)], shell=False, close_fds=True)
            with self.assertRaises(ValueError):
                local_files.reveal_delivery(self.run, key, client_host="192.0.2.1")

    def test_zip_only_contains_original_outputs_and_report(self):
        snapshot = runs.get_run_status(self.run)
        bundle = self.root.parent / "bundle.zip"
        (self.root / "input.txt").write_text("private")
        run_review.export_zip(bundle, self.root, snapshot, self.saved, "<p>Report</p>")
        with ZipFile(bundle) as archive:
            self.assertEqual(archive.namelist(), ["report.html", "outputs/result.txt"])
            self.assertEqual(archive.read("outputs/result.txt"), b"final")
        self.output.write_text("changed")
        with patch.object(deployments, "_docker") as docker:
            with self.assertRaisesRegex(ValueError, "no longer matches"):
                deployments.start(self.run)
            docker.assert_not_called()
        with self.assertRaises(ValueError):
            run_review.export_zip(bundle, self.root, snapshot, self.saved, "")
        self.output.unlink()
        self.output.symlink_to(self.root / "input.txt")
        with self.assertRaises(ValueError):
            run_review.export_zip(bundle, self.root, snapshot, self.saved, "")

    def test_report_has_assignments_and_no_raw_context(self):
        self.saved["nodes"] = [dict(id="draft", assigned_agent_id="<writer>", status="SUCCEEDED",
                                    goal="secret prompt", dependencies=["research"])]
        self.saved["run_events"] = [dict(event_type="task.started", created_at="2026-01-01T00:00:00",
                                           actor_id="editor", data={"text": "private body"})]
        team = run_review.team_data(self.saved, {"editor": (2, 12, 16)})
        report = team_panel.report_html(runs.get_run_status(self.run), team)
        for text in ("&lt;writer&gt;", "editor", "28 tokens", "research", "draft"):
            self.assertIn(text, report)
        for text in ("<writer>", "secret prompt", "private body", str(self.root), "<script"):
            self.assertNotIn(text, report)

    def test_no_model_needed_to_read_chat(self):
        identity = chat.allocate_chat()
        with patch.object(chat, "_client", side_effect=AssertionError):
            self.assertEqual(chat.resume_chat(identity).history(), [])

    def test_setup_and_application_actions_are_explicit_and_local(self):
        with patch.object(preflight, "_docker") as docker:
            with self.assertRaises(ValueError):
                preflight.prepare("192.0.2.1")
            docker.assert_not_called()
        with patch.object(preflight, "check", return_value=dict(engine=True, missing=[preflight.IMAGE])), \
             patch.object(preflight, "_docker", return_value=True) as docker:
            preflight.prepare("127.0.0.1")
            self.assertEqual(docker.call_args.args[:3], ("build", "-t", preflight.IMAGE))
        directory = self.root / ".deployment"
        directory.mkdir()
        deployments._save(directory, dict(status="STOPPED", entry="index.html"))
        with patch.object(deployments, "start") as start:
            for identity, host in [(self.run, None), ("b"*32, "127.0.0.1")]:
                with self.assertRaises(ValueError):
                    local_controls.manage("start", identity, host)
            local_controls.manage("start", self.run, "127.0.0.1")
            start.assert_called_once_with(self.run)
