import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.hitl.service import ExecutionContext, HumanApprovalService
from src.hitl.store import ApprovalStore
from src.orchestration.models import Action, ToolResult
from src.tools.executor import ToolExecutor


class PythonReviewTests(unittest.TestCase):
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
            self.assertEqual(launches, ["main.py"])
            human.decide_approval("task", waiting.request_id, "approve")
            helper.write_text("import subprocess\nvalue = 3\n", encoding="utf-8")
            self.assertEqual(executor.execute_action(context, action, waiting.request_id).status, "MISMATCH")
            self.assertEqual(launches, ["main.py"])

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
