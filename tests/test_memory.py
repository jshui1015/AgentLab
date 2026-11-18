import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from src.memory import MemoryStore
from src.orchestration.graph_memory import GraphMemory, load_provider
from src.orchestration.models import Task
from src.orchestration.run_events import RunClock


ROOT = Path(__file__).resolve().parents[1]


def experience(**updates):
    return {"task_id": "source-1", "subtask_id": "code-1", "attempt": 1,
            "role": "coder", "outcome": "SUCCEEDED", "validation_scope": "final",
            "topics": ["text", "testing"],
            "summary": "Normalize case and test empty input for word count.",
            "feedback_summary": "Independent checks passed.",
            "applicability": "Word counting with explicit case rules.", **updates}


class MemoryStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "memory" / "experiences.sqlite"
        self.store = MemoryStore(self.path)

    def test_empty_read_does_not_create_database_or_directory(self):
        self.assertEqual(self.store.retrieve_memory("coder", "coder", "text"), [])
        self.assertFalse(self.path.parent.exists())

    def test_record_survives_new_process_and_keeps_provenance(self):
        memory_id = self.store.record_experience("coder", experience())
        script = ("import json,sys; from src.memory import MemoryStore; "
                  "print(json.dumps(MemoryStore(sys.argv[1]).retrieve_memory('coder','coder','text')))")
        result = subprocess.run([sys.executable, "-c", script, str(self.path)],
                                cwd=ROOT, check=True, capture_output=True, text=True, timeout=15)
        rows = json.loads(result.stdout)
        self.assertEqual(rows[0]["id"], memory_id)
        self.assertEqual(rows[0]["source_task_id"], "source-1")
        self.assertEqual(rows[0]["attempt"], 1)

    def test_agents_with_same_role_have_separate_memories(self):
        first = self.store.record_experience("dev-a", experience())
        second = self.store.record_experience("dev-b", experience())
        self.assertNotEqual(first, second)
        self.assertEqual([item["id"] for item in self.store.retrieve_memory("dev-a", "coder", "text")], [first])
        self.assertEqual([item["id"] for item in self.store.retrieve_memory("dev-b", "coder", "text")], [second])
        self.assertEqual(self.store.retrieve_memory("dev-a", "verifier", "text"), [])
        self.assertEqual(self.store.retrieve_memory("stranger", "coder", "text"), [])

    def test_identity_is_a_bound_parameter_not_sql(self):
        self.store.record_experience("coder", experience())
        self.assertEqual(self.store.retrieve_memory("coder' OR 1=1 --", "coder", "text"), [])

    def test_replay_returns_same_id_and_does_not_add_rows(self):
        first = self.store.record_experience("coder", experience(idempotency_key="external-1"))
        replay = self.store.record_experience("coder", experience(idempotency_key="external-2"))
        self.assertEqual(first, replay)
        self.assertEqual(len(self.store.retrieve_memory("coder", "coder", "text")), 1)

    def test_conflicting_replay_cannot_overwrite_result(self):
        self.store.record_experience("coder", experience())
        with self.assertRaisesRegex(ValueError, "different content"):
            self.store.record_experience("coder", experience(outcome="FAILED"))
        self.assertEqual(self.store.retrieve_memory("coder", "coder", "text")[0]["outcome"], "SUCCEEDED")

    def test_next_attempt_is_a_separate_experience(self):
        failed = self.store.record_experience("coder", experience(outcome="FAILED"))
        fixed = self.store.record_experience("coder", experience(attempt=2))
        self.assertNotEqual(failed, fixed)
        self.assertEqual(len(self.store.retrieve_memory("coder", "coder", "text")), 2)

    def test_failure_feedback_and_scope_are_visible_in_injected_summary(self):
        self.store.record_experience("coder", experience(outcome="FAILED", validation_scope="local",
            feedback_summary="Empty input raised ZeroDivisionError.", applicability="Mean calculation."))
        row = self.store.retrieve_memory("coder", "coder", "ZeroDivisionError")[0]
        self.assertIn("[FAILED; validation_scope=local]", row["summary"])
        self.assertIn("ZeroDivisionError", row["summary"])
        self.assertIn("Mean calculation", row["summary"])

    def test_chinese_query_matches_inside_longer_chinese_text(self):
        self.store.record_experience("coder", experience(topics=[], summary="处理空输入避免除零并补充边界测试"))
        self.assertEqual(len(self.store.retrieve_memory("coder", "coder", "空输入")), 1)

    def test_ranking_limit_and_unrelated_query(self):
        self.store.record_experience("coder", experience(task_id="weak", topics=[], summary="Check empty input."))
        strong = self.store.record_experience("coder", experience(task_id="strong", topics=["sorting"],
            summary="Sorting empty input must preserve a valid empty output."))
        rows = self.store.retrieve_memory("coder", "coder", "sorting empty", limit=1)
        self.assertEqual([item["id"] for item in rows], [strong])
        self.assertEqual(self.store.retrieve_memory("coder", "coder", "photovoltaic"), [])
        self.assertEqual(self.store.retrieve_memory("coder", "coder", "text", limit=0), [])

    def test_raw_messages_approval_arguments_and_unknown_fields_are_rejected(self):
        for field in ("messages", "private_chat", "approval_parameters", "api_key", "actor_id"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.store.record_experience("coder", experience(**{field: "must-not-be-stored"}))
        self.assertFalse(self.path.exists())

    def test_recognizable_credentials_are_removed_before_storage(self):
        secrets = ("sk-example-secret-token-123456789", "ghp_0123456789abcdefghijkl", "basic-password")
        summary = (f"Read inputs. api_key={secrets[0]}; Authorization: Bearer {secrets[1]}; "
                   f"https://user:{secrets[2]}@example.com/private")
        self.store.record_experience("coder", experience(summary=summary))
        raw = self.path.read_bytes()
        for secret in secrets:
            self.assertNotIn(secret.encode(), raw)
        stored = self.store.retrieve_memory("coder", "coder", "inputs")[0]["summary"]
        self.assertIn("[REDACTED]", stored)
        self.assertIn("Read inputs", stored)

    def test_quoted_credentials_and_private_key_are_removed(self):
        summary = ('Read inputs. password="two word secret"; '
                   '-----BEGIN PRIVATE KEY-----\nPRIVATE-MATERIAL\n-----END PRIVATE KEY-----')
        self.store.record_experience("coder", experience(summary=summary))
        raw = self.path.read_bytes()
        self.assertNotIn(b"two word secret", raw)
        self.assertNotIn(b"PRIVATE-MATERIAL", raw)

    def test_basic_authorization_and_unquoted_spaced_secret_are_removed(self):
        summary = "Read inputs; Authorization: Basic dXNlcjpwYXNz; password=two word secret; keep tests"
        self.store.record_experience("coder", experience(summary=summary))
        raw = self.path.read_bytes()
        self.assertNotIn(b"dXNlcjpwYXNz", raw)
        self.assertNotIn(b"two word secret", raw)
        self.assertIn("keep tests", self.store.retrieve_memory("coder", "coder", "inputs")[0]["summary"])

    def test_invalid_records_fail_without_creating_database(self):
        changes = [{"outcome": value} for value in ("RUNNING", "WAITING_APPROVAL", "UNKNOWN", [])]
        changes += [{"attempt": value} for value in (0, -1, True, "1")]
        changes += [{"summary": ""}, {"summary": "x" * 1201}, {"summary": "password remains here"},
                    {"role": ""}, {"topics": "text"}, {"task_id": None}, {"validation_scope": "guessed"}]
        for change in changes:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.store.record_experience("coder", experience(**change))
        self.assertFalse(self.path.exists())

    def test_query_arguments_are_validated(self):
        for limit in (-1, True, 21, "3"):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                self.store.retrieve_memory("coder", "coder", "text", limit)
        for actor in ("", " coder", "coder\n", None):
            with self.subTest(actor=actor), self.assertRaises(ValueError):
                self.store.retrieve_memory(actor, "coder", "text")

    def test_concurrent_first_writes_and_replays_are_atomic(self):
        def write(_):
            return MemoryStore(self.path).record_experience("coder", experience())
        with ThreadPoolExecutor(max_workers=8) as pool:
            ids = list(pool.map(write, range(16)))
        self.assertEqual(len(set(ids)), 1)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM experiences").fetchone()[0], 1)

    def test_concurrent_distinct_writes_are_not_lost(self):
        def write(number):
            return MemoryStore(self.path).record_experience("coder", experience(task_id=f"source-{number}"))
        with ThreadPoolExecutor(max_workers=8) as pool:
            ids = list(pool.map(write, range(16)))
        self.assertEqual(len(set(ids)), 16)
        self.assertEqual(len(self.store.retrieve_memory("coder", "coder", "text", limit=20)), 16)


class ProviderContractTests(unittest.TestCase):
    def test_adapter_terminal_write_and_saved_replay_keep_one_experience(self):
        with tempfile.TemporaryDirectory() as folder:
            store = MemoryStore(Path(folder) / "memory.sqlite")
            task = Task("Count text", Path(folder), memory_mode="on")
            clock = RunClock(task.id)
            adapter = GraphMemory(task, clock, store, "src.memory")
            result = {"status": "SUCCEEDED", "subtasks": [{"id": "code-1", "assigned_agent_id": "coder",
                       "attempt_count": 1, "status": "SUCCEEDED", "goal": "Count text"}],
                      "results": {"code-1": {"execution": {"events": [{"action": "read_file"}]}}}}
            adapter.finish(result)
            before = store.retrieve_memory("coder", "coder", "text")
            self.assertEqual(len(before), 1)
            restored = GraphMemory(task, clock, store, "src.memory", saved={"memory": adapter.state})
            with patch.object(store, "record_experience", side_effect=AssertionError("replayed provider write")):
                restored.finish(result)
            self.assertEqual(store.retrieve_memory("coder", "coder", "text"), before)

    def test_module_provider_is_loadable_and_adapter_can_inject_it(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {
            "AGENTLAB_MEMORY_PROVIDER": "src.memory", "AGENTLAB_MEMORY_DB": str(Path(folder) / "memory.sqlite")
        }):
            provider, provider_id = load_provider("on")
            memory_id = provider.record_experience("dev", experience())
            task = Task("Count words", Path(folder), memory_mode="on")
            clock = RunClock(task.id)
            adapter = GraphMemory(task, clock, provider, provider_id)
            context = adapter.context("dev", "coder", "text testing", node_id="next-task")
            self.assertEqual([row["id"] for row in context["memories"]], [memory_id])
            self.assertEqual(adapter.state["errors"], [])
            self.assertEqual([event["event_type"] for event in clock.events],
                             ["task.started", "memory.retrieved", "memory.context.injected"])
            isolated = adapter.context("other-dev", "coder", "text testing", node_id="other-node")
            self.assertEqual(isolated["memories"], [])

    def test_off_adapter_never_calls_backend_and_creates_no_database(self):
        class ForbiddenProvider:
            def retrieve_memory(self, *args, **kwargs):
                raise AssertionError("off called retrieve_memory")
            def record_experience(self, *args, **kwargs):
                raise AssertionError("off called record_experience")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            task = Task("Count words", path, memory_mode="off")
            adapter = GraphMemory(task, RunClock(task.id), ForbiddenProvider(), "forbidden")
            self.assertIsNone(adapter.context("coder", "coder", "text"))
            adapter.finish({"status": "SUCCEEDED"})
            self.assertEqual(list(path.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
