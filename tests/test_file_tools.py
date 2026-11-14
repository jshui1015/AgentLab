import tempfile
import unittest
from pathlib import Path

from src.tools.files import FileTools


class FileToolsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="agentlab-files-")
        self.addCleanup(self.temp.cleanup)
        self.workspace = Path(self.temp.name) / "workspace"
        self.files = FileTools(self.workspace)

    def test_update_and_delete_existing_file(self):
        self.assertTrue(self.files.write_file("report.md", "old").success)
        self.assertTrue(self.files.update_file("report.md", "new").success)
        self.assertEqual(self.files.read_file("report.md").output, "new")
        self.assertTrue(self.files.delete_file("report.md").success)
        self.assertFalse((self.workspace / "report.md").exists())

    def test_update_requires_existing_file(self):
        result = self.files.update_file("missing.md", "new")
        self.assertFalse(result.success)
        self.assertIn("已有", result.error)

    def test_delete_requires_existing_file(self):
        result = self.files.delete_file("missing.md")
        self.assertFalse(result.success)
        self.assertIn("已有", result.error)

    def test_unsupported_extensions_are_rejected(self):
        for path in ("report.pdf", "report.docx", "archive.zip"):
            with self.subTest(path=path):
                self.assertFalse(self.files.write_file(path, "blocked").success)
                self.assertFalse((self.workspace / path).exists())

    def test_path_escape_is_rejected(self):
        outside = Path(self.temp.name) / "outside.md"
        self.assertFalse(self.files.write_file("../outside.md", "blocked").success)
        self.assertFalse(self.files.delete_file(str(outside)).success)
        self.assertFalse(outside.exists())

    def test_read_only_input_cannot_be_modified_or_deleted(self):
        inputs = self.workspace / "inputs"
        inputs.mkdir()
        target = inputs / "input.md"
        target.write_text("input", encoding="utf-8")
        files = FileTools(self.workspace, read_only_paths=(inputs,))
        self.assertFalse(files.update_file("inputs/input.md", "changed").success)
        self.assertFalse(files.delete_file("inputs/input.md").success)
        self.assertEqual(target.read_text(encoding="utf-8"), "input")


if __name__ == "__main__":
    unittest.main()
