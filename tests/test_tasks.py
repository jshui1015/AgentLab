import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from src.evaluation.validators import validate_task
from src.orchestration.models import Task
from src.orchestration.tasks import load_task_definition, prepare_workspace


ROOT = Path(__file__).resolve().parents[1]


class TaskDefinitionTests(unittest.TestCase):
    def test_definition_preserves_original_request_clarifications_and_tracking_policy(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "tasks") as folder:
            path = Path(folder) / "traceable.json"
            path.write_text(json.dumps({
                "name": "traceable",
                "goal": "Build the implementation.",
                "original_user_request": "Build a team-shared booking system.",
                "clarifications": [{"question": "Offline?", "answer": "No, shared across devices."}],
                "requirement_tracking": True,
                "inputs": {},
                "outputs": ["booking.py"],
                "validator": "agent",
            }), encoding="utf-8")

            definition = load_task_definition(path, ROOT)

            self.assertEqual(definition.original_user_request, "Build a team-shared booking system.")
            self.assertEqual(definition.clarifications[0]["answer"], "No, shared across devices.")
            self.assertTrue(definition.requirement_tracking)

    def test_three_registered_tasks_load_and_prepare_inputs(self):
        for name in ("word_count", "line_count", "normalize_spaces", "beijing_time"):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as folder:
                definition = load_task_definition(ROOT / "tasks" / f"{name}.json", ROOT)
                prepare_workspace(definition, Path(folder))
                self.assertEqual(definition.name, name)
                if definition.inputs:
                    self.assertTrue((Path(folder) / "input.txt").is_file())

    def test_rejects_unknown_validator_and_escaping_paths(self):
        base = {
            "name": "bad", "goal": "bad task",
            "inputs": {"input.txt": "fixtures/word_count.txt"},
            "outputs": ["result.txt"], "validator": "line_count",
        }
        for change in (
            {"validator": "arbitrary_python"},
            {"outputs": ["../outside.txt"]},
            {"inputs": {"../input.txt": "fixtures/word_count.txt"}},
            {"inputs": {"input.txt": "../../README.md"}},
        ):
            with self.subTest(change=change), tempfile.TemporaryDirectory(dir=ROOT / "tasks") as folder:
                path = Path(folder) / "bad.json"
                path.write_text(json.dumps(base | change), encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_task_definition(path, ROOT)

    def test_validator_rejects_wrong_output(self):
        with tempfile.TemporaryDirectory() as folder:
            workspace = Path(folder)
            (workspace / "input.txt").write_text("one\ntwo\n", encoding="utf-8")
            (workspace / "result.txt").write_text("99\n", encoding="utf-8")
            task = Task("count", workspace, name="line_count",
                        input_files=("input.txt",), output_files=("result.txt",),
                        validator="line_count")
            self.assertFalse(validate_task(task, workspace).success)

    def test_beijing_time_validator_rejects_wrong_timezone(self):
        with tempfile.TemporaryDirectory() as folder:
            workspace = Path(folder)
            (workspace / "beijing_time.txt").write_text(
                "2026-10-17 12:00:00+00:00\n", encoding="utf-8"
            )
            task = Task("time", workspace, name="beijing_time",
                        output_files=("beijing_time.txt",), validator="beijing_time")
            result = validate_task(task, workspace)
            self.assertFalse(result.success)
            self.assertIn("UTC+08:00", result.error)


class GenericTaskSmokeTests(unittest.TestCase):
    def test_json_mock_completes_two_additional_tasks_in_docker(self):
        for name in ("line_count", "normalize_spaces", "beijing_time"):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as run_root:
                result = subprocess.run(
                    [sys.executable, "-X", "utf8", str(ROOT / "src" / "cli" / "main.py"),
                     "--agent", "json-mock", "--task", str(ROOT / "tasks" / f"{name}.json"),
                     "--run-root", run_root], cwd=ROOT, capture_output=True, text=True,
                    encoding="utf-8", timeout=60, check=False,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                run = next(Path(run_root).iterdir())
                summary = json.loads((run / "run.json").read_text(encoding="utf-8"))
                self.assertEqual(summary["status"], "SUCCEEDED")
                self.assertEqual(summary["task_name"], name)


if __name__ == "__main__":
    unittest.main()
