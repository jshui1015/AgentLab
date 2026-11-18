import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from src.hitl.service import ExecutionContext
from src.sandbox.execution_snapshot import ExecutionSnapshot


class ExecutionSnapshotTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "posix", "requires directory symlinks")
    def test_symlinked_temp_base_keeps_entry_and_output_boundaries(self):
        factory = tempfile.TemporaryDirectory
        with factory() as folder:
            root = Path(folder).resolve()
            actual = root / "actual"
            actual.mkdir()
            alias = root / "alias"
            alias.symlink_to(actual, target_is_directory=True)
            workspace = root / "work"
            workspace.mkdir()
            (workspace / "main.py").write_text("print('ok')", encoding="utf-8")
            runner = Mock()
            runner.execution_config.return_value = {"image": "test-image"}
            context = ExecutionContext("task", "agent", "subtask", 1)
            with patch("src.sandbox.execution_snapshot.tempfile.TemporaryDirectory",
                       side_effect=lambda **options: factory(dir=alias, **options)):
                snapshot = ExecutionSnapshot(workspace, "main.py", runner, ("result.txt",), context=context)
                try:
                    self.assertEqual(snapshot.root, snapshot.root.resolve())
                    self.assertEqual(snapshot.output_root, snapshot.output_root.resolve())
                    self.assertEqual(snapshot.binding["entry"], "main.py")
                    self.assertEqual((snapshot.root / "main.py").read_text(), "print('ok')")
                finally:
                    snapshot.close()
                with self.assertRaisesRegex(ValueError, "执行入口必须是快照内Python文件"):
                    ExecutionSnapshot(workspace, "../outside.py", runner, context=context)
                with self.assertRaisesRegex(ValueError, "不能将代码或目录设为可写"):
                    ExecutionSnapshot(workspace, "main.py", runner, ("../outside.txt",), context=context)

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
