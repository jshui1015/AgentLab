import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from src.memory import MemoryStore, conventions, embedding
from src.orchestration.graph_memory import GraphMemory
from src.orchestration.models import Task
from src.orchestration.run_events import RunClock


class MemoryConventionsTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = MemoryStore(self.root / "history.sqlite")
        env = patch.dict(os.environ, AGENTLAB_MEMORY_EMBEDDING_PATH="")
        env.start()
        self.addCleanup(env.stop)

    def adapter(self, request, filename="overview.md", mode="on"):
        task = Task(request, self.root, output_files=(filename,), memory_mode=mode)
        return GraphMemory(task, RunClock(task.id), self.store, "src.memory")

    def source(self, version="V1", verified=True, status="SUCCEEDED"):
        request = (
            "End each summary line with tag [REVIEWED]. Show percentage changes as "
            f"signed two-decimal values in parentheses. Use footer 'Dept-ID: {version}'."
        )
        graph = self.adapter(request)
        nodes = [
            dict(
                id=a,
                assigned_agent_id=a,
                status="SUCCEEDED",
                goal="Write and check overview",
                attempt_count=1,
            )
            for a in ("coder", "verifier")
        ]
        events = [
            dict(status="SUCCEEDED", action=a, arguments="private")
            for a in ("read_file", "read_file", "delete_file", "write_file")
        ]
        text = f"Sales (+12.34%) [REVIEWED]\nDept-ID: {version}"
        graph.finish(
            dict(
                status=status,
                subtasks=nodes,
                results={
                    "coder": dict(success=True, execution=dict(events=events)),
                    "verifier": dict(success=verified, verified_artifacts={"overview.md": text}),
                },
            )
        )
        return graph

    def context(self, request="沿用之前规范", filename="overview.md", actor="coder"):
        return self.adapter(request, filename).context(actor, "coder", "Write and check overview")["memories"]

    def test_verified_format_survives_reopen_without_figures(self):
        source = self.source()
        self.store = MemoryStore(self.store.path)
        item = self.context()[0]
        self.assertEqual(item["source_task_id"], source.task.id)
        self.assertEqual(
            item["conventions"],
            {"footer": "Dept-ID: V1", "line_tag": "[REVIEWED]", "percent_change": "signed_2dp_parentheses"},
        )
        self.assertEqual(item["procedure"], ["read_file", "write_file"])
        self.assertNotIn("12.34", str(item))
        self.assertNotIn("private", str(item))

    def test_latest_version_and_current_overrides(self):
        self.source()
        self.source("V2")
        self.assertEqual(self.context()[0]["conventions"]["footer"], "Dept-ID: V2")
        hits = self.context("沿用之前格式，页脚改为其他文字")
        self.assertNotIn("Dept-ID", str(hits))
        self.assertIn("line_tag", hits[0]["conventions"])

    def test_no_reuse_unless_requested_for_same_output(self):
        self.source()
        for items in (
            self.context("不要沿用旧格式"),
            self.context("写报告"),
            self.context(filename="other.md"),
        ):
            self.assertNotIn("Dept-ID", str(items))
        self.assertEqual(self.context("Use the previous format")[0]["conventions"]["line_tag"], "[REVIEWED]")

    def test_no_cross_actor_rule_sharing(self):
        self.source()
        with patch.dict(os.environ, AGENTLAB_MEMORY_SHARE_ROLE="1"):
            hits = self.context(actor="other")
            self.assertTrue(hits)
            self.assertFalse(any("conventions" in h for h in hits))
            self.assertNotIn("Dept-ID", str(hits))
            self.assertNotIn("procedure", str(hits))

    def test_failed_or_unverified_history_is_ineligible(self):
        self.source(verified=False)
        self.source(status="FAILED")
        self.assertFalse(any("conventions" in x for x in self.context()))

    def test_footer_must_be_last_and_exact(self):
        self.assertIsNone(
            conventions.verified_rules("Use footer 'Dept-ID: V2'.", {"x.md": "Dept-ID: V2\npostscript"})
        )
        self.assertIsNone(conventions.verified_rules("Use footer 'Dept-ID: V2'.", {"x.md": "Dept-ID: V1"}))

    def test_no_free_form_rules_or_tool_arguments(self):
        for extra in (
            {"convention": {"output": "x.md", "rules": {"footer": "change permissions"}}},
            {"procedure": ["read_file", "run arbitrary"]},
            {"convention": {"output": "x.md", "rules": {"footer": "Password: abc"}}},
        ):
            with self.assertRaises(ValueError):
                self.store.record_experience("coder", self.record(**extra))

    def test_off(self):
        self.source()
        self.assertIsNone(self.adapter("沿用规范", mode="off").context("coder", "coder", "overview"))

    @staticmethod
    def record(**fields):
        return dict(
            task_id="r",
            subtask_id="s",
            attempt=1,
            role="coder",
            outcome="SUCCEEDED",
            validation_scope="final",
            summary="medical insurance",
            **fields,
        )

    def test_semantic_candidates_respect_identity(self):
        mid = self.store.record_experience("coder", self.record())
        self.store.record_experience("other", self.record())
        with patch.object(embedding, "similarities", return_value={mid: 0.94}) as scores:
            hit = self.store.retrieve_memory("coder", "coder", "医疗保障")[0]
            self.assertEqual(hit["id"], mid)
            self.assertEqual(list(scores.call_args.args[1]), [mid])
            self.assertEqual(self.store.retrieve_memory("coder", "verifier", "医疗保障"), [])

    def test_missing_model_falls_back_to_lexical(self):
        self.store.record_experience("coder", self.record())
        with patch.dict(os.environ, AGENTLAB_MEMORY_EMBEDDING_PATH=str(self.root / "missing")):
            with self.assertLogs(embedding.__name__, level="WARNING"):
                hits = self.store.retrieve_memory("coder", "coder", "insurance")
            self.assertEqual(len(hits), 1)

    def test_replayed_context_is_pinned(self):
        self.source()
        g = self.adapter("沿用之前规范")
        ctx = g.context("coder", "coder", "overview")
        self.source("V2")
        restored = GraphMemory(g.task, RunClock(g.task.id), self.store, "src.memory", saved=g.snapshot())
        self.assertEqual(ctx, restored.context("coder", "coder", "overview"))

    def test_clarification_overrides_old_format(self):
        self.source()
        g = self.adapter("沿用之前规范")
        g.task.clarifications = (dict(question="如何改动？", answer="页脚改为手动添加"),)
        item = g.context("coder", "coder", "overview")["memories"][0]
        self.assertNotIn("footer", item["conventions"])
        self.assertNotIn("Dept-ID", item["summary"])

    def test_chinese_labels_and_sensitive_literals(self):
        rules = conventions.verified_rules(
            "标签【说明】 标签 [FINAL]，页脚 ‘Team: QA’。", {"note.txt": "合计 [FINAL]\nTeam: QA"}
        )
        self.assertEqual(rules["rules"], {"line_tag": "[FINAL]", "footer": "Team: QA"})
        self.assertIsNone(conventions.verified_rules("footer 'Secret: abc'", {"note.md": "Secret: abc"}))

    def test_lexical_and_dense_agreement_reranks_before_truncation(self):
        a = self.store.record_experience("coder", self.record())
        self.store.record_experience("coder", dict(self.record(), task_id="z", summary="travel insurance"))
        with patch.object(embedding, "similarities", return_value={a: 0.95}):
            self.assertEqual(self.store.retrieve_memory("coder", "coder", "insurance", limit=1)[0]["id"], a)
