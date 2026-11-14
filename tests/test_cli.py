"""Unified CLI acceptance tests using real persisted snapshots, no API calls."""
import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.application import runs as application
from src.cli.app import main
from src.cli import runs as cli_runs
from src.orchestration.checkpoints import CheckpointStore


class UnifiedCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.run_id = "a" * 32
        self.workspace = self.root / "runs" / self.run_id
        self.workspace.mkdir(parents=True)
        self.root_patch = patch.object(application, "PROJECT_ROOT", self.root)
        self.root_patch.start()
        self.addCleanup(self.root_patch.stop)

    def invoke(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = main(list(args))
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def snapshot(self, phase="safe", states=("SUCCEEDED", "FAILED", "CANCELLED", "WAITING_APPROVAL", "RUNNING")):
        nodes = [{"id": f"node{i}", "task_id": self.run_id, "goal": "test node",
                  "dependencies": [], "acceptance_criteria": ["done"], "assigned_agent_id": "coder" if i == 0 else "verifier",
                  "status": state, "attempt_count": 2 if i == 0 else 0,
                  "input_files": ["input.txt"], "output_files": ["report.md"]}
                 for i, state in enumerate(states)]
        payload = {"task_id": self.run_id, "phase": phase, "nodes": nodes, "revisions": 1,
            "plan": '{"subtasks":[]}', "metadata": {}, "children": {}, "feedback": {},
            "events": [], "history": [], "negotiation": None,
            "results": {"node1": {"success": False, "error": "independent test failed"}}}
        CheckpointStore(self.workspace / "checkpoint.sqlite").save(payload)
        report = {"task_id": self.run_id, "status": "WAITING_APPROVAL", "subtasks": nodes,
                  "revision_count": 1, "elapsed": 1.2345, "results": payload["results"]}
        (self.workspace / "graph.json").write_text(json.dumps(report), encoding="utf-8")
        return payload

    def disk_state(self):
        return {str(p.relative_to(self.root)): (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
                for p in self.root.rglob("*")}

    def test_status_contains_nodes_checkpoint_and_errors(self):
        self.snapshot()
        code, out, err = self.invoke("status", "--run-id", self.run_id)
        self.assertEqual((code, err), (0, ""))
        for text in ("Task status: WAITING_APPROVAL", "Checkpoint phase: safe", "Safe to resume: yes",
                     "Subtask ID", "Role", "Status", "Attempts", "Inputs", "Outputs", "node0", "coder",
                     "input.txt", "report.md", "independent test failed"):
            self.assertIn(text, out)

    def test_metrics_counts_rate_and_na(self):
        self.snapshot()
        code, out, err = self.invoke("metrics", "--run-id", self.run_id)
        self.assertEqual((code, err), (0, ""))
        for text in ("Total nodes", "Succeeded", "Failed", "Cancelled", "Waiting", "33.33% (1/3)",
                     "Total attempts", "Revisions", "1.23 s", "Total elapsed time (including waits)", "N/A"):
            self.assertIn(text, out)
        self.assertRegex(out, r"Total nodes\s*\| 5")
        for label in ("Succeeded", "Failed", "Cancelled", "Waiting", "Revisions"):
            self.assertRegex(out, label + r"\s*\| 1")
        self.assertRegex(out, r"Total attempts\s*\| 2")

    def test_queries_never_load_models_or_modify_run_directory(self):
        self.snapshot()
        before = self.disk_state()
        with patch.object(application, "create_agent", side_effect=AssertionError("model constructed")), \
             patch.object(application, "load_settings", side_effect=AssertionError("config loaded")), \
             patch("urllib.request.OpenerDirector.open", side_effect=AssertionError("network called")):
            for command in ("status", "metrics"):
                self.assertEqual(self.invoke(command, "--run-id", self.run_id)[0], 0)
        self.assertEqual(before, self.disk_state())

    def test_invalid_and_nonexistent_ids_are_readable_errors(self):
        for run_id, expected in (("../outside", "运行ID"), ("b" * 32, "找不到该运行")):
            for command in ("status", "metrics", "resume"):
                with self.subTest(command=command, run_id=run_id):
                    code, out, err = self.invoke(command, "--run-id", run_id)
                    self.assertEqual(code, 2)
                    self.assertIn(expected, err)
                    self.assertNotIn("Traceback", err)

    def test_missing_checkpoint_allows_report_queries_but_refuses_resume(self):
        self.snapshot()
        (self.workspace / "checkpoint.sqlite").unlink()
        before = self.disk_state()
        code, out, err = self.invoke("status", "--run-id", self.run_id)
        self.assertEqual(code, 0)
        self.assertIn("No resumable checkpoint", out)
        self.assertIn("Safe to resume: no", out)
        self.assertEqual(self.invoke("metrics", "--run-id", self.run_id)[0], 0)
        code, _, err = self.invoke("resume", "--run-id", self.run_id)
        self.assertEqual(code, 2)
        self.assertIn("找不到该运行的检查点", err)
        self.assertEqual(before, self.disk_state())

    def test_missing_snapshots_and_empty_checkpoint_have_clear_errors(self):
        for setup in (False, True):
            if setup:
                CheckpointStore(self.workspace / "checkpoint.sqlite")
            for command in ("status", "metrics", "resume"):
                code, _, err = self.invoke(command, "--run-id", self.run_id)
                self.assertEqual(code, 2)
                self.assertNotIn("Traceback", err)
                self.assertIn("error:", err)

    def test_corrupt_sqlite_and_incomplete_payload_do_not_crash(self):
        path = self.workspace / "checkpoint.sqlite"
        for contents in (b"not a database", None):
            if contents is not None:
                path.write_bytes(contents)
            else:
                path.unlink()
                CheckpointStore(path).save({"task_id": self.run_id, "phase": "safe"})
            before = self.disk_state()
            for command in ("status", "metrics", "resume"):
                code, _, err = self.invoke(command, "--run-id", self.run_id)
                self.assertEqual(code, 2)
                self.assertIn("error:", err)
                self.assertNotIn("Traceback", err)
            self.assertEqual(before, self.disk_state())

    def test_corrupt_report_is_a_readable_error(self):
        self.snapshot()
        (self.workspace / "graph.json").write_text("broken")
        for command in ("status", "metrics"):
            code, _, err = self.invoke(command, "--run-id", self.run_id)
            self.assertEqual(code, 2)
            self.assertIn("无法读取 graph.json", err)

    def test_unsafe_checkpoint_shows_scene_and_refuses_replay(self):
        self.snapshot(phase="handler:node0", states=("RUNNING",))
        with patch.object(application, "_execute", side_effect=AssertionError("replayed")), \
             patch.object(application, "create_agent", side_effect=AssertionError("model called")):
            code, out, err = self.invoke("status", "--run-id", self.run_id)
            self.assertEqual(code, 0)
            self.assertIn("Safe to resume: no", out)
            self.assertIn("Manual review required: handler:node0", out)
            code, _, err = self.invoke("resume", "--run-id", self.run_id)
            self.assertEqual(code, 2)
            self.assertIn("禁止自动重复执行", err)

    def test_run_and_resume_dispatch_directly_to_application(self):
        result = {"run_id": self.run_id, "status": "SUCCEEDED", "workspace": str(self.workspace)}
        with patch.object(cli_runs, "start_run", return_value=result) as start:
            code, out, err = self.invoke("run", "--task", "tasks/python_heap.json", "--max-revisions", "1")
            self.assertEqual(code, 0)
            start.assert_called_once_with(Path("tasks/python_heap.json"), 1)
            self.assertIn(self.run_id, out)
        with patch.object(cli_runs, "resume_run", return_value=result) as resume:
            self.assertEqual(self.invoke("resume", "--run-id", self.run_id)[0], 0)
            resume.assert_called_once_with(self.run_id)
        result.update(status="FAILED", error="bad plan")
        with patch.object(cli_runs, "start_run", return_value=result):
            code, _, err = self.invoke("run", "--task", "tasks/python_heap.json")
            self.assertEqual(code, 1)
            self.assertIn("bad plan", err)

    def test_zero_nodes_and_missing_elapsed_are_na(self):
        self.snapshot(states=())
        (self.workspace / "checkpoint.sqlite").unlink()
        report = json.loads((self.workspace / "graph.json").read_text())
        report.pop("elapsed")
        (self.workspace / "graph.json").write_text(json.dumps(report))
        code, out, err = self.invoke("metrics", "--run-id", self.run_id)
        self.assertEqual(code, 0)
        self.assertRegex(out, r"Subtask completion rate\s*\| N/A")
        self.assertNotIn("0.000 s", out)

    def test_terminal_control_characters_are_not_rendered(self):
        self.snapshot()
        path = self.workspace / "graph.json"
        report = json.loads(path.read_text())
        report["error"] = "bad\x1b[31m\nerror"
        path.write_text(json.dumps(report))
        code, out, _ = self.invoke("status", "--run-id", self.run_id)
        self.assertEqual(code, 0)
        self.assertNotIn("\x1b", out)
        self.assertIn("Current error: bad", out)

    def test_help_and_argument_errors_work_through_module_entrypoints(self):
        for module in ("src.cli.app", "src.cli", "src.cli.graph"):
            result = subprocess.run([sys.executable, "-m", module, "--help"],
                capture_output=True, text=True, encoding="utf-8", timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("usage:", result.stdout)
        for args in ([], ["status"], ["run", "--task", "example.json", "--max-revisions", "4"]):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
                main(args)
            self.assertEqual(caught.exception.code, 2)
