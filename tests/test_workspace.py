import tempfile
import unittest
from pathlib import Path

from src.sandbox.workspace import WorkspaceManager
from src.tools.files import FileTools


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="agentlab-workspace-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.manager = WorkspaceManager(self.base / "runs")
        self.source = self.base / "source.md"
        self.source.write_text("input", encoding="utf-8")

    def test_workspace_is_separate_and_inputs_are_read_only(self):
        first = self.manager.open_workspace("task-1", "subtask-1", 1, "coder")
        second = self.manager.open_workspace("task-1", "subtask-1", 1, "researcher")
        self.assertNotEqual(first.work, second.work)
        self.assertFalse(second.work.is_relative_to(first.work))

        staged = self.manager.stage_inputs(first, {"inputs/source.md": self.source})
        self.assertEqual(staged, ("inputs/source.md",))
        files = FileTools(first.work, read_only_paths=(first.inputs,))
        self.assertEqual(files.read_file("inputs/source.md").output, "input")
        self.assertFalse(files.write_file("inputs/source.md", "changed").success)
        self.assertEqual(files.read_file("inputs/source.md").output, "input")

    def test_publish_and_stage_artifact_by_id(self):
        producer = self.manager.open_workspace("task-1", "producer", 1, "coder")
        consumer = self.manager.open_workspace("task-1", "consumer", 1, "verifier")
        files = FileTools(producer.work)
        self.assertTrue(files.write_file("result.md", "verified").success)
        artifact = self.manager.publish_artifacts(producer, ["result.md"])[0]
        self.assertEqual(artifact.sha256, __import__("hashlib").sha256(b"verified").hexdigest())

        staged = self.manager.stage_artifact(consumer, artifact, "inputs/upstream.md")
        self.assertEqual(staged, "inputs/upstream.md")
        self.assertEqual(
            FileTools(consumer.work).read_file("inputs/upstream.md").output,
            "verified",
        )

        self.manager.invalidate_artifacts(producer, [artifact.id])
        with self.assertRaises(ValueError):
            self.manager.stage_artifact(consumer, artifact, "inputs/again.md")

    def test_invalid_identifiers_and_outputs_are_rejected(self):
        with self.assertRaises(ValueError):
            self.manager.open_workspace("../task", "subtask", 1, "coder")
        workspace = self.manager.open_workspace("task-2", "subtask-2", 1, "coder")
        with self.assertRaises(ValueError):
            self.manager.publish_artifacts(workspace, ["../outside.md"])


if __name__ == "__main__":
    unittest.main()
