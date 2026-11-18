import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from src.agents.json_agent import JsonAgent
from src.application import human_requests, memory_lab, runs
from src.config import Settings
from src.memory import MemoryStore
from src.orchestration.graph_memory import GraphMemory
from src.orchestration.models import Task
from src.orchestration.run_events import RunClock


def seed(store, actor="coder"):
    return store.record_experience(actor, {"task_id": "earlier-task", "subtask_id": "count", "attempt": 1,
        "role": "coder", "outcome": "FAILED", "validation_scope": "final", "topics": ["text"],
        "summary": "Read the current text before counting words; handle empty input.",
        "feedback_summary": "An earlier empty-input case failed."})


class MemoryRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.database = self.root / "memory.sqlite"
        self.backend = MemoryStore(self.database)
        (self.root / "tasks").mkdir()
        (self.root / "tasks/input.txt").write_text("Agent agent memory\n")
        self.task_path = self.root / "tasks/task.json"
        self.task_path.write_text(json.dumps({"name": "memory", "goal": "Count the current text and save an English report.",
            "inputs": {"input.txt": "input.txt"}, "outputs": ["report.md"], "validator": "agent", "memory_mode": "on"}))
        for change in (patch.object(runs, "PROJECT_ROOT", self.root),
                       patch.object(runs, "load_settings", return_value=Settings()),
                       patch.object(runs, "create_agent", side_effect=memory_lab.demo_agent_factory),
                       patch.dict(os.environ, {"AGENTLAB_MEMORY_PROVIDER": "src.memory"})):
            change.start()
            self.addCleanup(change.stop)

    def run_task(self, **options):
        return runs.start_run(self.task_path, max_workers=1, max_revisions=0, memory_path=self.database, **options)

    def test_configured_on_mode_reaches_prompts_checkpoint_and_terminal_write(self):
        source = seed(self.backend)
        result = self.run_task()
        self.assertEqual(result["status"], "SUCCEEDED", result)
        saved = runs.read_run_checkpoint(result["run_id"])
        self.assertEqual(saved["metadata"]["task"]["memory_mode"], "on")
        trace = memory_lab.memory_trace(result["run_id"])
        coder = next(row for row in trace["retrievals"] if row["actor_id"] == "coder")
        self.assertEqual([item["id"] for item in coder["items"]], [source])
        verifier = [row for row in trace["retrievals"] if row["actor_id"] == "verifier"]
        self.assertTrue(verifier)
        self.assertTrue(all(row["items"] == [] for row in verifier))
        self.assertIn("Memory context received: 1", (Path(result["workspace"]) / "report.md").read_text())
        self.assertTrue(all(row["memory_id"] for row in trace["writes"]))
        self.assertTrue(any("Scripted check" in row["feedback"] for row in trace["writes"]))

    def test_invalidated_attempt_makes_actual_revision_feedback_retrievable(self):
        prior = Task("Stable sorted text", self.root, memory_mode="on")
        memory = GraphMemory(prior, RunClock(prior.id), self.backend, "src.memory")
        accepted = {"id": "names", "assigned_agent_id": "coder", "attempt_count": 2,
                    "goal": "Deduplicate Unicode text", "status": "SUCCEEDED"}
        memory.finish({"status": "SUCCEEDED", "subtasks": [accepted], "results": {},
                       "invalidated_results": [{
                           "subtask_id": "names", "attempt": 1,
                           "revision_feedback": "Use Unicode casefold keys and preserve first spelling.",
                           "result": {"local_verification": {"success": True, "feedback": "Draft passed local checks."}},
                       }]})
        next_task = Task("Deduplicate Unicode text", self.root, memory_mode="on")
        subsequent = GraphMemory(next_task, RunClock(next_task.id), self.backend, "src.memory")
        payload = subsequent.context("coder", "coder", next_task.goal, node_id="labels")
        failure = next(item for item in payload["memories"] if "INVALIDATED" in item["summary"])
        self.assertEqual(failure["source_task_id"], prior.id)
        self.assertIn("Unicode casefold keys", failure["summary"])
        self.assertNotIn("Draft passed local checks", failure["summary"])

    def test_off_override_never_reads_or_writes_memory(self):
        seed(self.backend)
        before = self.database.read_bytes()
        with patch.object(MemoryStore, "retrieve_memory", side_effect=AssertionError("off retrieved")), patch.object(
                MemoryStore, "record_experience", side_effect=AssertionError("off recorded")):
            result = self.run_task(memory_mode="off")
        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertEqual(before, self.database.read_bytes())
        self.assertNotIn("memory", runs.read_run_checkpoint(result["run_id"]))

    def test_word_frequency_goal_retrieves_text_experience(self):
        source = seed(self.backend)
        class WordClient(memory_lab.ScriptedMemoryClient):
            def complete(self, messages):
                if '"subtasks"' in messages[0]["content"]:
                    plan = json.loads(json.dumps(memory_lab.PLAN))
                    plan["subtasks"][0]["goal"] = "Count word frequencies and save a report."
                    return json.dumps(plan)
                return super().complete(messages)
        with patch.object(runs, "create_agent", side_effect=lambda *_: JsonAgent(WordClient())):
            result = self.run_task()
        self.assertEqual(result["status"], "SUCCEEDED", result)
        trace = memory_lab.memory_trace(result["run_id"])
        coder = next(row for row in trace["retrievals"] if row["actor_id"] == "coder")
        self.assertEqual([item["id"] for item in coder["items"]], [source])

    def test_completed_resume_preserves_writes_and_pinned_database(self):
        seed(self.backend)
        result = self.run_task()
        before = memory_lab.memory_trace(result["run_id"])
        other = self.root / "other.sqlite"
        with patch.dict(os.environ, {"AGENTLAB_MEMORY_DB": str(other)}):
            restored = runs.resume_run(result["run_id"])
        self.assertEqual(restored["status"], "SUCCEEDED")
        after = memory_lab.memory_trace(result["run_id"])
        self.assertEqual(before, after)
        self.assertFalse(other.exists())

    def test_waiting_run_preserves_context_without_recording_or_duplicating_it(self):
        class AskingClient(memory_lab.ScriptedMemoryClient):
            def complete(self, messages):
                if "执行任务的 Agent" in messages[0]["content"] and not any(
                        '"name": "request_clarification"' in item["content"] for item in messages if item["role"] == "assistant"):
                    return memory_lab._action("request_clarification", question="May I count case-insensitively?")
                return super().complete(messages)
        seed(self.backend)
        with patch.object(runs, "create_agent", side_effect=lambda *_: JsonAgent(AskingClient())):
            result = self.run_task()
            self.assertEqual(result["status"], "WAITING_HUMAN")
            initial = memory_lab.memory_trace(result["run_id"])
            self.assertEqual(initial["writes"], [])
            request = human_requests.list_requests(result["run_id"])[0]
            human_requests.answer_request(result["run_id"], request["id"], "Yes")
            restored = runs.resume_run(result["run_id"])
        self.assertEqual(restored["status"], "SUCCEEDED", restored)
        after = memory_lab.memory_trace(result["run_id"])
        coder_events = [e for e in after["events"] if e["event_type"] == "memory.retrieved" and e["actor_id"] == "coder"]
        self.assertEqual(len(coder_events), 1)
        self.assertTrue(after["writes"])

    def test_custom_actor_ids_remain_distinct_from_roles(self):
        class TeamClient(memory_lab.ScriptedMemoryClient):
            def complete(self, messages):
                if "coordinate as lead" in messages[0]["content"]:
                    plan = json.loads(json.dumps(memory_lab.PLAN))
                    for node in plan["subtasks"]:
                        node["capability"] = {"coder": "dev", "verifier": "qa"}[node["capability"]]
                    return json.dumps(plan)
                return super().complete(messages)
        roles = {actor: {"role": role, "title": actor, "prompt": "Perform this role."}
                 for actor, role in (("lead", "supervisor"), ("dev", "coder"), ("qa", "verifier"))}
        source = seed(self.backend, "dev")
        with patch.object(runs, "create_agent", side_effect=lambda *_: JsonAgent(TeamClient())):
            result = self.run_task(scenario_roles=roles)
        self.assertEqual(result["status"], "SUCCEEDED", result)
        trace = memory_lab.memory_trace(result["run_id"])
        self.assertEqual({row["actor_id"] for row in trace["writes"]}, set(roles))
        self.assertEqual(next(row for row in trace["retrievals"] if row["actor_id"] == "dev")["items"][0]["id"], source)

    def test_test_profile_resume_uses_only_test_configuration(self):
        from src.application import test_model
        class AskingClient(memory_lab.ScriptedMemoryClient):
            def complete(self, messages):
                if "执行任务的 Agent" in messages[0]["content"] and not any(
                        '"name": "request_clarification"' in item["content"] for item in messages if item["role"] == "assistant"):
                    return memory_lab._action("request_clarification", question="Confirm counting convention?")
                return super().complete(messages)
        settings = test_model.TestSettings(provider="deepseek", agent="deepseek", api_key="fixture-secret")
        factory = lambda *_: JsonAgent(AskingClient())
        result = self.run_task(_settings=settings, _agent_factory=factory)
        self.assertEqual(result["status"], "WAITING_HUMAN")
        request = human_requests.list_requests(result["run_id"])[0]
        human_requests.answer_request(result["run_id"], request["id"], "Confirmed")
        with patch.object(test_model, "load_test_settings", return_value=settings) as loader, patch.object(
                test_model, "test_agent_factory", return_value=factory), patch.object(
                runs, "load_settings", side_effect=AssertionError("Read ordinary configuration")):
            restored = runs.resume_run(result["run_id"])
        self.assertEqual(restored["status"], "SUCCEEDED", restored)
        loader.assert_called_once_with(self.root)
        self.assertNotIn("fixture-secret", json.dumps(runs.read_run_checkpoint(result["run_id"])))

    def test_provider_failure_is_visible_without_storing_sensitive_exception_text(self):
        with patch.object(MemoryStore, "retrieve_memory", side_effect=RuntimeError("sk-secret-must-not-persist")):
            result = self.run_task()
        trace = memory_lab.memory_trace(result["run_id"])
        self.assertTrue(trace["errors"])
        self.assertNotIn("sk-secret", json.dumps(trace))
        self.assertIn("Exclude this run", memory_lab.trace_markdown(trace))

    def test_optional_ledger_receives_complete_repair_instructions(self):
        planning_calls = []
        class RepairClient(memory_lab.ScriptedMemoryClient):
            def complete(self, messages):
                if '"subtasks"' in messages[0]["content"]:
                    planning_calls.append(messages)
                    if len(planning_calls) == 1:
                        plan = json.loads(json.dumps(memory_lab.PLAN))
                        plan["requirement_ledger"] = [{"id": "R1", "requirement": "Count text",
                            "origin": "inference", "source_quote": "", "critical": False,
                            "material_assumption": False, "acceptance_criteria": ["Mismatched criterion"]}]
                        return json.dumps(plan)
                    self_test.assertIn("do not invent ledger-only criteria", messages[-1]["content"])
                return super().complete(messages)
        self_test = self
        with patch.object(runs, "create_agent", side_effect=lambda *_: JsonAgent(RepairClient())):
            result = self.run_task()
        self.assertEqual(result["status"], "SUCCEEDED", result)
        self.assertEqual(len(planning_calls), 2)


class MemoryLabTests(unittest.TestCase):
    def test_offline_comparison_is_isolated_and_reports_no_quality_gain(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(runs, "PROJECT_ROOT", Path(folder)):
            stages = list(memory_lab.compare_demo())
            phase, rows, text, study = stages[-1]
            self.assertEqual([row[1] for row in rows], ["SUCCEEDED", "SUCCEEDED"])
            self.assertEqual(study["real_model_calls"], 0)
            self.assertEqual(study["execution"], "scripted_offline")
            self.assertEqual(study["runs"][0]["trace"]["retrievals"], [])
            self.assertTrue(study["runs"][1]["trace"]["retrievals"])
            self.assertIn("cannot establish a quality gain", phase)
            self.assertIn("Injected memory into context", text)
            self.assertIn("Saved experience", text)
            with patch.object(runs, "start_run", side_effect=AssertionError("Replay started a run")):
                replay = memory_lab.load_comparison(study["study_id"])
            self.assertEqual(replay[1], rows)
            self.assertEqual(replay[3], study)
            self.assertIn("without API calls", replay[0])
            with self.assertRaises(ValueError):
                memory_lab.load_comparison("../outside")

    def test_missing_real_model_configuration_does_not_start_a_run(self):
        with patch.object(memory_lab, "load_test_settings", return_value=Settings()), patch.object(runs, "start_run") as start:
            with self.assertRaisesRegex(ValueError, "NLP_TEST_API_KEY"):
                memory_lab.run_configured_task("tasks/word_count.json", True)
            start.assert_not_called()

    def test_concurrent_memory_and_scheduler_events_keep_sequence_and_actor_identity(self):
        with tempfile.TemporaryDirectory() as folder:
            task = Task("Count text", Path(folder), memory_mode="on")
            clock = RunClock(task.id)
            memory = GraphMemory(task, clock, MemoryStore(Path(folder) / "absent.sqlite"), "test")
            def emit(number):
                if number % 2:
                    memory.context("dev", "coder", "text", node_id=str(number))
                else:
                    clock.emit("run.resumed")
            with ThreadPoolExecutor(max_workers=8) as pool:
                list(pool.map(emit, range(40)))
            self.assertEqual([e["seq"] for e in clock.events], list(range(1, len(clock.events) + 1)))
            for event in clock.events:
                self.assertEqual(event["actor_id"], "dev" if event["event_type"].startswith("memory.") else "supervisor")


if __name__ == "__main__":
    unittest.main()
