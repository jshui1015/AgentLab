import subprocess
import json
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class SmokeTest(unittest.TestCase):
    def test_docker_execution_produces_expected_report(self):
        with tempfile.TemporaryDirectory(prefix="agentlab-smoke-") as run_root:
            self.check_run(Path(run_root), "mock")

    def test_json_agent_executes_through_real_docker(self):
        with tempfile.TemporaryDirectory(prefix="agentlab-json-smoke-") as run_root:
            self.check_run(Path(run_root), "json-mock")

    def check_run(self, run_root, mode):
        result = subprocess.run(
            # Match the child's stdout encoding to the UTF-8 decoder below.
            [sys.executable, "-X", "utf8", str(ROOT / "src" / "cli" / "main.py"),
             "--run-root", str(run_root), "--agent", mode],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        runs = list(run_root.iterdir())
        self.assertEqual(len(runs), 1)
        report = runs[0] / "result.md"
        self.assertTrue(report.is_file())
        self.assertIn("- agent: 2", report.read_text(encoding="utf-8"))
        self.assertIn("- team: 1", report.read_text(encoding="utf-8"))
        summary = json.loads((runs[0] / "run.json").read_text(encoding="utf-8"))
        self.assertEqual(summary["status"], "SUCCEEDED")
        self.assertEqual(summary["agent_type"], "MockAgent" if mode == "mock" else "JsonAgent")
        self.assertEqual([event["action"] for event in summary["events"]],
                         ["read_file", "write_file", "run_python", "finish"])


if __name__ == "__main__":
    unittest.main()
