import io
import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from src.cli.app import main as cli_main
from src.memory import MemoryStore
from src.orchestration.graph_memory import GraphMemory, topics
from src.orchestration.models import Task
from src.orchestration.run_events import RunClock
from src.ui import gradio_app


def _exp(**updates):
    base = {
        "task_id": "t-1",
        "subtask_id": "n-1",
        "attempt": 1,
        "role": "coder",
        "outcome": "SUCCEEDED",
        "validation_scope": "final",
        "topics": ["webapp", "database"],
        "summary": "Migrate SQLite schema before inserting dashboard analytics rows.",
        "feedback_summary": "Verified.",
        "applicability": "Flask + SQLite follow-up runs",
    }
    base.update(updates)
    return base


class MemoryOptimizationTests(unittest.TestCase):
    def test_expanded_topics_cover_modern_domains_and_output_extensions(self):
        self.assertIn("webapp", topics("Build a Flask workshop registration app", outputs=("app.py", "templates/index.html")))
        self.assertIn("database", topics("Persist records in SQLite with schema migration"))
        self.assertIn("slides", topics("Generate semiconductor outlook HTML slide deck", outputs=("slides.html",)))
        self.assertIn("finance", topics("Semiconductor equity valuation and margin analysis"))
        self.assertIn("newsroom", topics("Draft press briefing with fact-check citations"))
        self.assertIn("data", topics("Export monthly metrics", outputs=("summary.csv",)))

    def test_graph_memory_extracts_concrete_goal_outputs_and_rework_lessons(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MemoryStore(Path(tmp) / "memory.sqlite")
            task = Task("Build Flask booking dashboard", Path(tmp), memory_mode="on",
                        output_files=("app.py", "test_app.py"))
            profiles = {"lead": {"role": "supervisor"}, "dev": {"role": "coder"}, "qa": {"role": "verifier"}}
            memory = GraphMemory(task, RunClock(task.id), store, "src.memory", profiles=profiles)
            accepted = {
                "id": "impl",
                "assigned_agent_id": "dev",
                "attempt_count": 2,
                "goal": "Implement Flask booking dashboard with SQLite migration",
                "output_files": ["app.py", "test_app.py"],
                "status": "SUCCEEDED",
            }
            memory.finish({
                "status": "SUCCEEDED",
                "subtasks": [accepted],
                "results": {"impl": {"execution": {"events": [{"action": "run_python"}]}}},
                "invalidated_results": [{
                    "subtask_id": "impl",
                    "attempt": 1,
                    "revision_feedback": "Missing status column in existing bookings table on restart.",
                    "result": {"execution": {"events": [{"action": "run_python"}]}},
                }],
            })
            rows = store.retrieve_memory("dev", "coder", "Flask SQLite migration status column", limit=5)
            succeeded = next(r for r in rows if r["outcome"] == "SUCCEEDED")
            self.assertIn("Implement Flask booking dashboard", succeeded["summary"])
            self.assertIn("app.py, test_app.py", succeeded["summary"])
            self.assertIn("Missing status column", succeeded["summary"])
            self.assertIn("Applies when:", succeeded["summary"])

    def test_idf_bm25_ranks_specific_rare_term_above_common_boilerplate(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MemoryStore(Path(tmp) / "memory.sqlite")
            # Insert several generic records containing common words ("flask", "app")
            for idx in range(6):
                store.record_experience("coder", _exp(
                    task_id=f"generic-{idx}",
                    topics=["webapp"],
                    summary="Build a Flask app and run tests before delivery.",
                    feedback_summary="Verified.",
                    applicability="General Flask app",
                ))
            # Insert one specific record with a rare term ("casefold" / "tiebreaker")
            specific_id = store.record_experience("coder", _exp(
                task_id="specific-1",
                topics=["webapp", "sorting"],
                summary="Use deterministic tiebreaker ordering in Flask app summary cards.",
                feedback_summary="Resolved tiebreaker mismatch.",
                applicability="Flask summary cards",
            ))
            rows = store.retrieve_memory("coder", "coder", "Flask app tiebreaker", limit=3)
            self.assertEqual(rows[0]["id"], specific_id)

    def test_recency_decay_prefers_newer_record_on_equal_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "memory.sqlite"
            store = MemoryStore(db_path)
            old_id = store.record_experience("coder", _exp(task_id="old-task", summary="Check SQLite WAL persistence."))
            new_id = store.record_experience("coder", _exp(task_id="new-task", summary="Check SQLite WAL persistence."))
            old_ts = (datetime.now(timezone.utc) - timedelta(days=240)).isoformat()
            conn = sqlite3.connect(db_path)
            try:
                conn.execute("UPDATE experiences SET created_at=? WHERE id=?", (old_ts, old_id))
                conn.commit()
            finally:
                conn.close()
            rows = store.retrieve_memory("coder", "coder", "SQLite WAL persistence", limit=2)
            self.assertEqual([r["id"] for r in rows], [new_id, old_id])
            self.assertGreater(rows[0]["score"], rows[1]["score"])

    def test_topk_deduplication_in_store_and_graph_memory_context(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MemoryStore(Path(tmp) / "memory.sqlite")
            for idx in range(5):
                store.record_experience("coder", _exp(
                    task_id=f"dup-{idx}",
                    summary="Identical boilerplate Flask lesson.",
                ))
            distinct_id = store.record_experience("coder", _exp(
                task_id="distinct-1",
                summary="Distinct Flask lesson about SQLite column migration.",
            ))
            # Direct store deduplicate=True returns only 2 unique lessons instead of 3 duplicates
            deduped = store.retrieve_memory("coder", "coder", "Flask lesson", limit=3, deduplicate=True)
            self.assertEqual(len(deduped), 2)
            self.assertIn(distinct_id, [r["id"] for r in deduped])

            # GraphMemory.context automatically deduplicates Top-3 injected memories
            task = Task("Flask lesson", Path(tmp), memory_mode="on")
            gm = GraphMemory(task, RunClock(task.id), store, "src.memory")
            ctx = gm.context("coder", "coder", "Flask lesson", node_id="n1")
            self.assertEqual(len(ctx["memories"]), 2)
            self.assertIn(distinct_id, [m["id"] for m in ctx["memories"]])

    def test_stats_prune_duplicates_and_cli_memory_commands(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "memory.sqlite"
            store = MemoryStore(db_path)
            for idx in range(4):
                store.record_experience("coder", _exp(task_id=f"dup-{idx}"))
            store.record_experience("coder", _exp(task_id="unique-1", summary="Unique lesson about slides."))

            before = store.stats()
            self.assertEqual(before["total"], 5)
            self.assertEqual(before["unique_lessons"], 2)
            self.assertEqual(before["duplicate_rows"], 3)

            # Test CLI stats --json
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli_main(["memory", "stats", "--db", str(db_path), "--json"])
            self.assertEqual(rc, 0)
            parsed = json.loads(buf.getvalue())
            self.assertEqual(parsed["duplicate_rows"], 3)

            # Test CLI prune --keep 1 --json
            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                rc2 = cli_main(["memory", "prune", "--db", str(db_path), "--keep", "1", "--json"])
            self.assertEqual(rc2, 0)
            pruned = json.loads(buf2.getvalue())
            self.assertEqual(pruned["removed"], 3)
            self.assertEqual(pruned["remaining"], 2)

            after = store.stats()
            self.assertEqual(after["total"], 2)
            self.assertEqual(after["duplicate_rows"], 0)

    def test_bilingual_cross_language_recall(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MemoryStore(Path(tmp) / "memory.sqlite")
            en_id = store.record_experience("coder", _exp(
                task_id="en-1",
                topics=["database"],
                summary="Run SQLite schema migration before inserting rows.",
                applicability="SQLite persistence",
            ))
            zh_id = store.record_experience("coder", _exp(
                task_id="zh-1",
                topics=["slides"],
                summary="修复幻灯片翻页重叠问题，保证仅当前页可见。",
                applicability="HTML 幻灯片",
            ))
            # Chinese query recalls English SQLite migration memory
            zh_query_hits = store.retrieve_memory("coder", "coder", "数据库 表迁移", limit=3)
            self.assertTrue(any(r["id"] == en_id for r in zh_query_hits))
            # English query recalls Chinese slide deck memory
            en_query_hits = store.retrieve_memory("coder", "coder", "slide deck presentation", limit=3)
            self.assertTrue(any(r["id"] == zh_id for r in en_query_hits))

    def test_outcome_utility_feedback_ranks_helpful_memories_and_flags_low_utility(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MemoryStore(Path(tmp) / "memory.sqlite")
            helpful = store.record_experience("coder", _exp(task_id="h-1", summary="Validate booking room capacity."))
            unhelpful = store.record_experience("coder", _exp(task_id="u-1", summary="Validate booking room capacity."))
            for _ in range(3):
                store.record_outcome_feedback([helpful], succeeded=True)
                store.record_outcome_feedback([unhelpful], succeeded=False)

            rows = store.retrieve_memory("coder", "coder", "booking room capacity", limit=2)
            self.assertEqual(rows[0]["id"], helpful)
            self.assertGreater(rows[0]["score"], rows[1]["score"])
            self.assertEqual(rows[0]["helped_succeeded_count"], 3)

            st = store.stats()
            self.assertEqual(st["total_injections"], 6)
            self.assertEqual(st["helped_succeeded"], 3)
            self.assertEqual(st["low_utility_ids"], [unhelpful])

            # GraphMemory.finish records feedback once (idempotent on replay)
            task = Task("Validate booking room capacity", Path(tmp), memory_mode="on")
            gm = GraphMemory(task, RunClock(task.id), store, "src.memory")
            ctx = gm.context("coder", "coder", "booking room capacity", node_id="n1")
            self.assertTrue(ctx["memories"])
            gm.finish({"status": "SUCCEEDED", "subtasks": [], "results": {}})
            st2 = store.stats()
            self.assertGreater(st2["total_injections"], 6)
            before_replay = st2["total_injections"]
            gm.finish({"status": "SUCCEEDED", "subtasks": [], "results": {}})
            self.assertEqual(store.stats()["total_injections"], before_replay)

    def test_opt_in_role_shared_pool_respects_default_isolation_and_verification_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MemoryStore(Path(tmp) / "memory.sqlite")
            verified_peer = store.record_experience("dev-a", _exp(
                task_id="peer-ok", role="coder", outcome="SUCCEEDED", validation_scope="final",
                summary="Use SQLite schema migration for Flask follow-up.",
            ))
            failed_peer = store.record_experience("dev-a", _exp(
                task_id="peer-fail", role="coder", outcome="FAILED", validation_scope="local",
                summary="Failed SQLite schema migration attempt.",
            ))
            verifier_mem = store.record_experience("qa-a", _exp(
                task_id="qa-ok", role="verifier", outcome="SUCCEEDED", validation_scope="final",
                summary="SQLite schema migration check.",
            ))

            task = Task("Flask SQLite schema migration", Path(tmp), memory_mode="on")
            profiles = {"lead": {"role": "supervisor"}, "dev-b": {"role": "coder"}, "qa": {"role": "verifier"}}

            # Default: strict actor isolation (dev-b sees nothing)
            with patch.dict(os.environ, {"AGENTLAB_MEMORY_SHARE_ROLE": "0"}):
                gm_off = GraphMemory(task, RunClock(task.id), store, "src.memory", profiles=profiles)
                ctx_off = gm_off.context("dev-b", "coder", "Flask SQLite schema migration", node_id="n1")
                self.assertEqual(ctx_off["memories"], [])

            # Opt-in: dev-b sees ONLY peer's SUCCEEDED+final same-role memory (marked shared=True)
            with patch.dict(os.environ, {"AGENTLAB_MEMORY_SHARE_ROLE": "1"}):
                gm_on = GraphMemory(task, RunClock(task.id), store, "src.memory", profiles=profiles)
                ctx_on = gm_on.context("dev-b", "coder", "Flask SQLite schema migration", node_id="n2")
                ids = [m["id"] for m in ctx_on["memories"]]
                self.assertEqual(ids, [verified_peer])
                self.assertNotIn(failed_peer, ids)
                self.assertNotIn(verifier_mem, ids)
                self.assertTrue(ctx_on["memories"][0].get("shared"))

    def test_gradio_sidebar_attaches_injected_memories_and_db_stats(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = MemoryStore(Path(tmp) / "memory.sqlite")
            mid = db.record_experience("dev", _exp(task_id="src-99"))
            fake_cp = {
                "metadata": {},
                "memory": {
                    "mode": "on",
                    "retrievals": {
                        "k1": {
                            "actor_id": "dev",
                            "injected": True,
                            "items": [{"id": mid, "actor_id": "dev", "source_task_id": "src-99",
                                       "summary": "Migrate SQLite schema before inserting rows."}],
                        }
                    },
                },
            }
            with patch.object(gradio_app.runs, "read_run_checkpoint", return_value=fake_cp), \
                 patch("src.memory._store", return_value=db):
                enriched = gradio_app._attach_interaction_metrics("a" * 32, {"total_elapsed_seconds": 5.0})
            self.assertEqual(enriched["injected_memory_count"], 1)
            self.assertEqual(enriched["injected_memories"][0]["source_task_id"], "src-99")
            self.assertEqual(enriched["memory_db"]["total"], 1)

    def test_relevance_floor_and_relative_cutoff_drop_cross_family_noise(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MemoryStore(Path(tmp) / "memory.sqlite")
            wf1 = store.record_experience("coder", _exp(
                task_id="wf-1", topics=["word_frequency", "text"],
                summary="word_frequency: Normalize Unicode and preserve apostrophes.",
            ))
            wf2 = store.record_experience("coder", _exp(
                task_id="wf-2", topics=["word_frequency", "text"],
                summary="word_frequency: Break frequency ties alphabetically.",
            ))
            for idx, fam in enumerate(("sentiment", "sentiment", "deduplication", "deduplication", "retrieval", "retrieval")):
                store.record_experience("coder", _exp(
                    task_id=f"{fam}-{idx}", topics=[fam, "text"],
                    summary=f"{fam}: Apply {fam} rules to current text.",
                ))
            # Querying word_frequency + text must return ONLY the 2 relevant word_frequency seeds,
            # NOT pad slot #3 with an unrelated sentiment/deduplication record!
            rows = store.retrieve_memory("coder", "coder", "word_frequency text", limit=3)
            self.assertEqual({r["id"] for r in rows}, {wf1, wf2})
            self.assertEqual(len(rows), 2)
            # A multi-term unrelated query that only shares the ubiquitous token "text" must return []
            self.assertEqual(store.retrieve_memory("coder", "coder", "photovoltaic quantum text", limit=3), [])

    def test_hierarchical_semantic_distillation_and_cold_archiving(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "memory.sqlite"
            store = MemoryStore(db_path)
            # Record 3 verified episodic lessons under topic="database"
            m1 = store.record_experience("coder", _exp(
                task_id="db-1", topics=["database"],
                summary="Run ALTER TABLE migration before inserting new columns.",
            ))
            m2 = store.record_experience("coder", _exp(
                task_id="db-2", topics=["database"],
                summary="Enable WAL mode and foreign keys on SQLite startup.",
            ))
            m3 = store.record_experience("coder", _exp(
                task_id="db-3", topics=["database"],
                summary="Verify SQLite records survive container restart.",
            ))
            # Record a persistently unhelpful memory and give it 3 failed injections
            bad_id = store.record_experience("coder", _exp(
                task_id="db-bad", topics=["database"],
                summary="Unhelpful database advice that never succeeds.",
            ))
            for _ in range(3):
                store.record_outcome_feedback([bad_id], succeeded=False)

            # Archive low-utility memory via CLI -> moves to cold tier (excluded from hot retrieval, audit preserved)
            buf_arch = io.StringIO()
            with redirect_stdout(buf_arch):
                rc_arch = cli_main(["memory", "archive", "--db", str(db_path), "--min-injections", "3", "--json"])
            self.assertEqual(rc_arch, 0)
            arch_res = json.loads(buf_arch.getvalue())
            self.assertEqual(arch_res["archived"], 1)
            self.assertEqual(arch_res["archived_ids"], [bad_id])
            hot_after_arch = store.retrieve_memory("coder", "coder", "Unhelpful database advice", limit=5)
            self.assertNotIn(bad_id, [r["id"] for r in hot_after_arch])

            # Distill semantic playbooks via CLI
            buf_dist = io.StringIO()
            with redirect_stdout(buf_dist):
                rc_dist = cli_main(["memory", "distill", "--db", str(db_path), "--min-evidence", "3", "--json"])
            self.assertEqual(rc_dist, 0)
            dist_res = json.loads(buf_dist.getvalue())
            self.assertEqual(dist_res["distilled"], 1)
            self.assertEqual(dist_res["topics"], ["coder:coder:database"])

            # Hierarchical retrieval returns semantic playbook first (layer="semantic"), followed by episodic hits
            hits = store.retrieve_memory("coder", "coder", "SQLite database", limit=3)
            self.assertEqual(len(hits), 3)
            self.assertEqual(hits[0]["layer"], "semantic")
            self.assertIn("[SEMANTIC; topic=database; evidence=3]", hits[0]["summary"])
            self.assertEqual(hits[1]["layer"], "episodic")
            self.assertEqual(hits[2]["layer"], "episodic")

            # GraphMemory.context propagates layer="semantic" safely
            task = Task("SQLite database migration", Path(tmp), memory_mode="on")
            gm = GraphMemory(task, RunClock(task.id), store, "src.memory")
            ctx = gm.context("coder", "coder", "SQLite database migration", node_id="n1")
            self.assertEqual(ctx["memories"][0]["layer"], "semantic")

            # Stats reflect both semantic_lessons and archived_count
            st = store.stats()
            self.assertEqual(st["semantic_lessons"], 1)
            self.assertEqual(st["archived_count"], 1)
            self.assertEqual(st["total"], 4)  # Cold-archived record preserved for audit!


if __name__ == "__main__":
    unittest.main()
