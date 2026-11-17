import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.hitl.service import ExecutionContext, HumanApprovalService
from src.hitl.store import ApprovalStore
from src.orchestration.models import Action, ToolResult
from src.tools.executor import ToolExecutor


class PythonReviewTests(unittest.TestCase):
    def test_decimal_arithmetic_needs_no_review(self):
        from types import SimpleNamespace
        from src.sandbox.python_review import review_reasons

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            script = root / "allocation_check.py"
            snapshot = SimpleNamespace(root=root, manifest=[{"path": script.name}])
            script.write_text(
                'from decimal import Decimal, ROUND_HALF_UP\n'
                'print(Decimal("1.005").quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))\n',
                encoding="utf-8",
            )
            self.assertEqual(review_reasons(snapshot), [])
            script.write_text('from decimal import setcontext\n', encoding="utf-8")
            self.assertTrue(review_reasons(snapshot))

    def test_static_import_and_guarded_cli_entry(self):
        from types import SimpleNamespace

        from src.sandbox.python_review import review_reasons

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "entry.py"
            fixture = SimpleNamespace(root=root, manifest=[{"path": "entry.py"}])
            source = (
                'import sys\nimport importlib.util\n'
                'def main(argv):\n    return len(argv)\n'
                'if __name__ == "__main__":\n    sys.exit(main(sys.argv[1:]))\n'
            )
            path.write_text(source, encoding="utf-8")
            self.assertEqual(review_reasons(fixture), [])
            path.write_text(source + 'sys.path.clear()\n',
                            encoding="utf-8")
            reasons = " ".join(review_reasons(fixture))
            self.assertIn("sys", reasons)
            path.write_text(source + 'importlib.util.find_spec("package")\n', encoding="utf-8")
            self.assertIn("importlib.util", " ".join(review_reasons(fixture)))

    def test_routine_code_runs_and_risky_dependency_waits(self):
        class Runner:
            def execution_config(self):
                return {"image": "fixed-image", "network": "none"}

            def run_snapshot(self, *args):
                launches.append(args[1])
                return ToolResult(True)

        launches = []
        with tempfile.TemporaryDirectory() as folder, patch.dict(
            "os.environ", {"AGENTLAB_PYTHON_APPROVAL": "risk"}
        ):
            root = Path(folder)
            work = root / "work"
            work.mkdir()
            (work / "main.py").write_text(
                "from __future__ import annotations\nimport helpers\nprint(helpers.value)\n",
                encoding="utf-8",
            )
            helper = work / "helpers.py"
            helper.write_text("value = 1\n", encoding="utf-8")
            human = HumanApprovalService(ApprovalStore(root / "approval.sqlite"))
            executor = ToolExecutor(work, human, runner=Runner())
            context = ExecutionContext("task", "coder", "node", 1)
            action = Action("run_python", {"path": "main.py"})
            self.assertEqual(executor.execute_action(context, action).status, "SUCCEEDED")
            self.assertEqual(human.list_requests("task"), [])
            helper.write_text("import subprocess\nvalue = 2\n", encoding="utf-8")
            waiting = executor.execute_action(context, action)
            self.assertEqual(waiting.status, "WAITING_APPROVAL")
            question = human.get_request("task", waiting.request_id)["question"]
            self.assertIn("helpers.py", question)
            self.assertIn("subprocess", question)
            self.assertEqual(launches, ["main.py"])
            human.decide_approval("task", waiting.request_id, "approve")
            helper.write_text("import subprocess\nvalue = 3\n", encoding="utf-8")
            self.assertEqual(executor.execute_action(context, action, waiting.request_id).status, "MISMATCH")
            self.assertEqual(launches, ["main.py"])

    def test_fixed_cli_and_scoped_temp_files_can_run_without_approval(self):
        from types import SimpleNamespace

        from src.sandbox.python_review import review_reasons

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "app.py").write_text(
                "import argparse\nparser = argparse.ArgumentParser()\n", encoding="utf8")
            test = root / "test_cli.py"
            source = (
                'import os, subprocess, sys, tempfile\n'
                'with tempfile.TemporaryDirectory() as scratch:\n'
                '    with open(os.path.join(scratch, "data.txt"), "w", encoding="utf-8") as data:\n'
                '        data.write("fixture")\n'
                '    assert os.path.isfile(os.path.join(scratch, "data.txt"))\n'
                '    os.replace(os.path.join(scratch, "data.txt"), os.path.join(scratch, "committed.txt"))\n'
                '    with open(os.path.join(scratch, "committed.txt"), "r", encoding="utf-8") as data:\n'
                '        assert data.read() == "fixture"\n'
                '    result = subprocess.run([sys.executable, "app.py", "--data", '
                'os.path.join(scratch, "committed.txt")], capture_output=True, text=True, timeout=10)\n'
            )
            snapshot = SimpleNamespace(root=root, manifest=[{"path": "app.py"}, {"path": test.name}])
            test.write_text(source, encoding="utf8")
            self.assertEqual(review_reasons(snapshot), [])
            for modified in (
                source.replace('"app.py"', '"-c"'),
                source.replace('"app.py"', '"unknown.py"'),
                source.replace('capture_output=True', 'shell=True'),
                source.replace('"data.txt"', '"../outside.txt"'),
                source.replace('"data.txt"', 'filename'),
                source.replace('os.path.join(scratch, "committed.txt"))', '"/workspace/user.txt")', 1),
                source.replace('    with open', '    scratch = "/"\n    with open'),
                source + 'subprocess.Popen(["ls"])\n',
            ):
                with self.subTest(source=modified):
                    test.write_text(modified, encoding="utf8")
                    self.assertTrue(review_reasons(snapshot))

    def test_ordinary_class_and_unittest_helpers_do_not_require_approval(self):
        from types import SimpleNamespace

        from src.sandbox.python_review import review_reasons

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "test_algorithm.py"
            (root / "test_delivered.py").write_text("", encoding="utf-8")
            source.write_text(
                'import unittest\n'
                'class UnionFind:\n'
                '    __slots__ = ("_count",)\n'
                '    def __init__(self):\n'
                '        self._count = 1\n'
                'class AlgorithmTest(unittest.TestCase):\n'
                '    def _check(self):\n'
                '        self.assertIsNone(UnionFind.__doc__)\n'
                '    def test_algorithm(self):\n'
                '        self._check()\n'
                'loader = unittest.TestLoader()\n'
                'suite = loader.loadTestsFromName("test_delivered")\n'
                'combined = unittest.TestSuite()\n'
                'combined.addTests(suite)\n'
                'result = unittest.TestResult()\n'
                'exports = getattr(UnionFind, "__all__", [])\n'
                'runner = unittest.TextTestRunner()\n',
                encoding="utf-8",
            )
            snapshot = SimpleNamespace(root=root, manifest=[{"path": source.name}, {"path": "test_delivered.py"}])
            self.assertEqual(review_reasons(snapshot), [])
            for risk in ('import subprocess', 'open("output.txt", "w")',
                         'UnionFind.__dict__', 'unittest.TestLoader().loadTestsFromName("os")',
                         'loader.loadTestsFromName(name)', 'loader.loadTestsFromName("test_missing")',
                         'loader.loadTestsFromName("test_delivered.TestCase")',
                         'getattr(UnionFind, "__dict__")', 'getattr(UnionFind, name)'):
                with self.subTest(risk=risk):
                    source.write_text(risk, encoding="utf-8")
                    self.assertTrue(review_reasons(snapshot))
