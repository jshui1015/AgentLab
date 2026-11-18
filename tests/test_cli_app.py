"""Parser and application-call contract tests; never call a real model."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.application import runs as application
from src.cli import runs as cli_runs
from src.cli.app import build_parser, main
from src.cli.formatting import format_rate, format_seconds


class CliAppTests(unittest.TestCase):
    def invoke(self, args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = main(args)
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def test_help_and_command_arguments(self):
        code, out, _ = self.invoke(["--help"])
        self.assertEqual(code, 0)
        self.assertIn("agentlab", out)
        parser = build_parser()
        args = parser.parse_args(["run"])
        self.assertEqual(args.task, cli_runs.PROJECT_ROOT / "tasks" / "word_count.json")
        self.assertEqual(args.max_revisions, 1)
        for command in ("status", "metrics", "resume"):
            args = parser.parse_args([command, "--run-id", "a" * 32])
            self.assertEqual(args.command, command)
            self.assertEqual(args.run_id, "a" * 32)
            self.assertTrue(callable(args.handler))

    def test_run_passes_path_and_revision_budget(self):
        result = {"run_id": "a" * 32, "status": "SUCCEEDED", "workspace": "/example"}
        with patch.object(cli_runs, "start_run", return_value=result) as start:
            code, out, err = self.invoke(["run", "--task", "tasks/python_heap.json", "--max-revisions", "2"])
        self.assertEqual(code, 0)
        start.assert_called_once_with(Path("tasks/python_heap.json"), 2)
        self.assertIn(result["run_id"], out)

    def test_queries_and_resume_call_expected_application_interface(self):
        for command, function, formatter in (("status", "get_run_status", "print_status"),
                                             ("metrics", "get_run_metrics", "print_metrics")):
            with patch.object(cli_runs, function, return_value={"run_id": "a" * 32}) as service, \
                 patch.object(cli_runs, formatter) as display:
                self.assertEqual(self.invoke([command, "--run-id", "a" * 32])[0], 0)
                service.assert_called_once_with("a" * 32)
                display.assert_called_once_with({"run_id": "a" * 32})
        result = {"run_id": "a" * 32, "status": "SUCCEEDED", "workspace": "/example"}
        with patch.object(cli_runs, "resume_run", return_value=result) as resume:
            self.assertEqual(self.invoke(["resume", "--run-id", result["run_id"]])[0], 0)
            resume.assert_called_once_with(result["run_id"])

    def test_waiting_is_successful_pause_and_other_results_are_nonzero(self):
        for status, expected in (("SUCCEEDED", 0), ("WAITING_APPROVAL", 0), ("WAITING_HUMAN", 0),
                                 ("FAILED", 1), ("CANCELLED", 1), ("RUNNING", 1), ("UNKNOWN", 1)):
            result = {"run_id": "a" * 32, "status": status, "workspace": "/example"}
            for command, function in (("run", "start_run"), ("resume", "resume_run")):
                args = [command] if command == "run" else [command, "--run-id", result["run_id"]]
                with self.subTest(status=status, command=command), patch.object(cli_runs, function, return_value=result):
                    self.assertEqual(self.invoke(args)[0], expected)

    def test_application_errors_use_parser_error_without_tracebacks(self):
        for exc in (FileNotFoundError("missing run"), ValueError("invalid ID"), TypeError("invalid argument")):
            with patch.object(cli_runs, "get_run_status", side_effect=exc):
                code, _, err = self.invoke(["status", "--run-id", "bad"])
                self.assertNotEqual(code, 0)
                self.assertIn(str(exc), err)
                self.assertNotIn("Traceback", err)

    def test_status_and_metrics_are_read_only_with_waiting_only_rate_na(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(application, "PROJECT_ROOT", Path(directory)):
            run_id = "a" * 32
            workspace = Path(directory) / "runs" / run_id
            workspace.mkdir(parents=True)
            report = workspace / "graph.json"
            report.write_text(json.dumps({"task_id": run_id, "status": "WAITING_HUMAN",
                "subtasks": [{"id": "node", "status": "WAITING_HUMAN", "attempt_count": 0}]}))
            before = (report.read_bytes(), report.stat().st_mtime_ns, workspace.stat().st_mtime_ns)
            with patch.object(application, "create_agent", side_effect=AssertionError("model called")), \
                 patch.object(application, "load_settings", side_effect=AssertionError("config loaded")):
                for command in ("status", "metrics"):
                    code, out, err = self.invoke([command, "--run-id", run_id])
                    self.assertEqual(code, 0)
                    if command == "metrics":
                        self.assertRegex(out, r"Subtask completion rate\s*\| N/A")
            self.assertEqual(before, (report.read_bytes(), report.stat().st_mtime_ns, workspace.stat().st_mtime_ns))
            self.assertEqual(list(workspace.iterdir()), [report])

    def test_numeric_formatting(self):
        self.assertEqual(format_seconds(None), "N/A")
        self.assertEqual(format_seconds(1.234), "1.23 s")
        self.assertEqual(format_rate(None), "N/A")
        self.assertEqual(format_rate(1 / 3), "33.33%")


class CompletionRateTests(unittest.TestCase):
    def test_completion_rate_uses_only_terminal_nodes(self):
        cases = [([], 0, 0, None), (["WAITING_APPROVAL", "WAITING_HUMAN", "PENDING", "RUNNING"], 0, 0, None),
                 (["SUCCEEDED", "WAITING_APPROVAL"], 1, 1, 1.0),
                 (["SUCCEEDED", "FAILED", "CANCELLED", "WAITING_DEPENDENCY", "READY"], 3, 1, 1 / 3),
                 (["FAILED", "CANCELLED"], 2, 0, 0.0)]
        for states, terminal_count, succeeded_count, rate in cases:
            snapshot = {"status": "RUNNING", "subtasks": [{"id": str(i), "status": status, "attempt_count": 1}
                        for i, status in enumerate(states)], "revision_count": 0, "process_elapsed_seconds": None}
            with self.subTest(states=states), patch.object(application, "get_run_status", return_value=snapshot):
                metrics = application.get_run_metrics("a" * 32)
            self.assertEqual(metrics["terminal_node_count"], terminal_count)
            self.assertEqual(metrics["succeeded_node_count"], succeeded_count)
            self.assertEqual(metrics["completion_rate"], rate)
            self.assertEqual(metrics["node_count"], len(states))
            self.assertIsNone(metrics["cumulative_elapsed_seconds"])
