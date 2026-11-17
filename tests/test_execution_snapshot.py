import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from src.hitl.service import ExecutionContext
from src.sandbox.execution_snapshot import ExecutionSnapshot


class ExecutionSnapshotTests(unittest.TestCase):
    def test_browser_assets_are_included_as_read_only_snapshot_inputs(self):
        with tempfile.TemporaryDirectory() as folder:
            workspace = Path(folder)
            (workspace / "test_dashboard.py").write_text("assert True", encoding="utf-8")
            (workspace / "static").mkdir()
            assets = {"dashboard.html": "<!doctype html><h1>Dashboard</h1>",
                      "static/style.css": "h1 { color: navy; }",
                      "static/dashboard.js": "document.body.dataset.ready = 'true';"}
            for path, content in assets.items():
                (workspace / path).write_text(content, encoding="utf-8")
            runner = Mock()
            runner.execution_config.return_value = {"image": "test-image"}

            snapshot = ExecutionSnapshot(
                workspace,
                "test_dashboard.py",
                runner,
                context=ExecutionContext("task", "agent", "subtask", 1),
            )
            try:
                self.assertTrue(set(assets) <= {entry["path"] for entry in snapshot.manifest})
                for path, content in assets.items():
                    self.assertEqual((snapshot.root / path).read_text(encoding="utf-8"), content)
            finally:
                snapshot.close()
            with self.assertRaisesRegex(ValueError, "数据/文档输出可写"):
                ExecutionSnapshot(workspace, "test_dashboard.py", runner, ("static/style.css",),
                                  context=ExecutionContext("task", "agent", "subtask", 1))

    def test_unsupported_file_type_still_fails_snapshot_creation(self):
        with tempfile.TemporaryDirectory() as folder:
            workspace = Path(folder)
            (workspace / "test.py").write_text("assert True", encoding="utf-8")
            (workspace / "payload.exe").write_bytes(b"not allowed")
            runner = Mock()
            runner.execution_config.return_value = {"image": "test-image"}

            with self.assertRaisesRegex(ValueError, "无法安全纳入执行快照"):
                ExecutionSnapshot(
                    workspace,
                    "test.py",
                    runner,
                    context=ExecutionContext("task", "agent", "subtask", 1),
                )


if __name__ == "__main__":
    unittest.main()
