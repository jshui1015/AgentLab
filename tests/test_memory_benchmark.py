import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.build_memory_benchmark import build
from src.agents.json_agent import JsonAgent
from src.application import runs
from src.application.test_model import TestSettings
from src.evaluation.memory_ab_runner import export_task, make_plan, run_experiment, select_cases, summarize
from src.evaluation.memory_benchmark import equal, grade, load_dataset, oracle, tokens

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "benchmarks/memory_ab/v1"


class BenchmarkOracleTests(unittest.TestCase):
    def test_unicode_apostrophes_and_underscores(self):
        self.assertEqual(tokens("ＣＡＦÉ cafe\u0301 Straße WE’RE x_y ４２"),
                         ["café", "café", "strasse", "we're", "x", "y", "42"])

    def test_word_counts_after_filtering_and_empty_input(self):
        self.assertEqual(oracle("word_frequency", {"text": "b B a A c", "stopwords": ["B"]}),
                         {"total_tokens": 3, "unique_tokens": 2, "frequencies": {"a": 2, "c": 1}, "top3": ["a", "c"]})
        self.assertEqual(oracle("word_frequency", {"text": "___...", "stopwords": []}),
                         {"total_tokens": 0, "unique_tokens": 0, "frequencies": {}, "top3": []})

    def test_negation_scope_and_contrast_are_hand_calculated(self):
        data = {"sentences": ["not good good", "not not bad", "not. excellent", "great but not bad",
                              "good but bad but reliable", "not very awful good", ""],
                "positive": ["good", "excellent", "great", "reliable"], "negative": ["bad", "awful"]}
        self.assertEqual(oracle("sentiment", data), {"scores": [0, -1, 1, 1, 1, 2, 0],
            "labels": ["neutral", "negative", "positive", "positive", "positive", "positive", "neutral"],
            "distribution": {"negative": 1, "neutral": 2, "positive": 4}})

    def test_dedup_preserves_order_multiplicity_and_empty_group(self):
        data = {"documents": [{"id": i, "text": t} for i, t in
                [("z", "a b"), ("a", "A B!"), ("b", "b a"), ("c", "a a b"), ("e", "..."), ("d", "")]]}
        self.assertEqual(oracle("deduplication", data), {"canonical_ids": ["a", "b", "c", "d"],
                         "clusters": [["a", "z"], ["b"], ["c"], ["d", "e"]], "duplicate_count": 2})

    def test_retrieval_uses_query_set_document_counts_and_id_ties(self):
        data = {"query": "x x y", "k": 2, "documents": [{"id": i, "text": t} for i, t in
                [("z", "x y"), ("a", "x x"), ("b", "y y x"), ("c", "none")]]}
        self.assertEqual(oracle("retrieval", data), {"ranked_ids": ["b", "a"],
                         "overlap_scores": {"a": 2, "b": 3, "c": 0, "z": 2}})
        data["query"] = ""
        self.assertEqual(oracle("retrieval", data)["ranked_ids"], [])

    def test_grader_rejects_duplicate_keys_types_extra_fields_and_fences(self):
        expected = {"count": 1, "ids": ["a", "b"]}
        for text in ['{"count":true,"ids":["a","b"]}', '{"count":1,"ids":["b","a"]}',
                     '{"count":1,"ids":["a","b"],"extra":0}', '{"count":1,"count":1,"ids":["a","b"]}',
                     '```json\n{"count":1,"ids":["a","b"]}\n```', '{"count":NaN}']:
            self.assertFalse(grade(text, expected)["exact_match"], text)
        self.assertEqual(grade('{"ids":["a","b"],"count":1}', expected)["field_score"], 1)
        self.assertFalse(equal(1, True))


class BenchmarkDatasetTests(unittest.TestCase):
    def test_all_fixture_bytes_reproducible_and_seed_sources_training_only(self):
        for name, content in build().items():
            self.assertEqual((DATA / name).read_bytes(), content.encode(), name)
        train = [json.loads(line) for line in (DATA / "train.jsonl").read_text().splitlines()]
        test, gold = load_dataset(DATA)
        seeds = json.loads((DATA / "seeds.json").read_text())
        self.assertEqual(len(train), 8)
        self.assertEqual(len(test), 24)
        self.assertEqual(len({c["id"] for c in train + test}), 32)
        self.assertFalse({json.dumps(c["input"], sort_keys=True) for c in train} &
                         {json.dumps(c["input"], sort_keys=True) for c in test})
        self.assertEqual({s["source_train_id"] for s in seeds}, {c["id"] for c in train})
        self.assertEqual(set(gold), {c["id"] for c in test})

    def test_small_plan_is_stratified_paired_and_budgeted(self):
        cases, _ = load_dataset(DATA)
        selected = select_cases(cases, 4)
        self.assertEqual(len({c["family"] for c in selected}), 4)
        plan = make_plan(selected, repeats=3)
        self.assertEqual(plan["planned_runs"], 24)
        self.assertEqual(plan["maximum_http_calls"], 288)
        for index in range(0, len(plan["schedule"]), 2):
            left, right = plan["schedule"][index:index + 2]
            self.assertEqual((left["case_id"], left["repeat"]), (right["case_id"], right["repeat"]))
            self.assertEqual({left["mode"], right["mode"]}, {"on", "off"})
        self.assertEqual(plan, make_plan(selected, repeats=3))

    def test_export_contains_no_gold_training_or_reference_code(self):
        cases, _ = load_dataset(DATA)
        contracts = json.loads((DATA / "contracts.json").read_text())
        with tempfile.TemporaryDirectory() as folder:
            path = export_task(Path(folder), "fixture", cases[0], contracts[cases[0]["family"]])
            config = json.loads(path.read_text())
            self.assertEqual(set(config["inputs"]), {"input.txt", "contract.md"})
            self.assertEqual({p.name for p in path.parent.iterdir()}, {"input.txt", "contract.md", "task.json"})
            self.assertNotIn("gold", config["goal"])
            output = Path(folder) / "should-not-start"
            with patch.dict(os.environ, {"AGENTLAB_MEMORY_PROVIDER": "custom.shared_provider"}):
                with self.assertRaisesRegex(ValueError, "snapshot isolation"):
                    run_experiment(DATA, cases[:1], make_plan(cases[:1], repeats=1), output, TestSettings())
            self.assertFalse(output.exists())

    def test_cli_default_is_plan_only_and_execution_needs_batch_ceiling(self):
        result = subprocess.run([sys.executable, "scripts/run_memory_benchmark.py", "--max-cases", "1", "--repeats", "1"],
                                cwd=ROOT, capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(result.stdout)["real_api_calls"], 0)
        refused = subprocess.run([sys.executable, "scripts/run_memory_benchmark.py", "--execute", "--max-cases", "1", "--repeats", "1"],
                                 cwd=ROOT, capture_output=True, text=True)
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("No calls made", refused.stderr)

    def test_summary_reports_negative_effect_false_accepts_and_pending(self):
        def row(mode, repeat, passed, status="SUCCEEDED"):
            return {"mode": mode, "case_id": "fixture", "repeat": repeat, "family": "sentiment", "difficulty": "boundary",
                    "status": status, "grade": {"exact_match": passed, "field_score": float(passed)},
                    "active_seconds": 2, "revisions": 0, "http_calls": 1, "failure_type": "none"}
        result = summarize([row("off", 1, True), row("on", 1, False), row("off", 2, False, "FAILED"),
                            row("on", 2, False, "WAITING_APPROVAL")])
        self.assertEqual(result["paired"]["exact_rate_delta_percentage_points"], -100)
        self.assertEqual(result["paired"]["off_wins"], 1)
        self.assertEqual(result["arms"]["on"]["pending"], 1)
        self.assertEqual(result["arms"]["on"]["terminal_or_setup_error"], 1)
        self.assertEqual(result["arms"]["on"]["false_accepts"], 1)


class BenchmarkGraphIntegrationTests(unittest.TestCase):
    def test_actual_graph_pair_uses_isolated_snapshots_and_never_manufactures_a_gain(self):
        # This fixture intentionally knows the reference algorithm: it tests plumbing,
        # not model quality. It ignores memory in both arms and makes zero API calls.
        class ReferenceFixture:
            def __init__(self):
                self.data = None
            def complete(self, messages):
                system = messages[0]["content"]
                action = lambda name, **kw: json.dumps({"name": name, "arguments": kw})
                if "只决定是否接受" in system:
                    return action("accept_task")
                if "coordinate as" in system:
                    goal = next(json.loads(m["content"])["goal"] for m in messages if m["role"] == "user" and '"goal"' in m["content"])
                    criterion = "Compute the current word_frequency input according to contract.md."
                    return json.dumps({"requirement_ledger": [{"id": "R1", "requirement": goal, "origin": "user_request", "source_quote": goal,
                        "critical": True, "material_assumption": False, "acceptance_criteria": [criterion]}], "subtasks": [
                        {"id": "solve", "goal": "Solve word_frequency text", "capability": "coder", "dependencies": [],
                         "inputs": ["input.txt", "contract.md"], "outputs": ["result.txt"], "acceptance_criteria": [criterion]},
                        {"id": "review", "goal": "Verify word_frequency text", "capability": "verifier", "dependencies": ["solve"],
                         "inputs": ["input.txt", "contract.md", "result.txt"], "outputs": [], "acceptance_criteria": [criterion]}]})
                if "独立文档Verifier" in system:
                    return action("finish", passed=True, feedback="Offline fixture verification, not a real model.")
                actions = [json.loads(m["content"])["name"] for m in messages if m["role"] == "assistant"]
                if "read_file" not in actions:
                    return action("read_file", path="input.txt")
                if self.data is None:
                    for m in reversed(messages):
                        if m["role"] == "user":
                            payload = json.loads(m["content"])
                            if payload.get("last_result", {}).get("success"):
                                self.data = json.loads(payload["last_result"]["output"])
                                break
                if "write_file" not in actions:
                    return action("write_file", path="result.txt", content=json.dumps(oracle("word_frequency", self.data)))
                return action("finish")
        cases, _ = load_dataset(DATA)
        selected = cases[:1]
        plan = make_plan(selected, repeats=1)
        with tempfile.TemporaryDirectory() as folder, patch.object(runs, "PROJECT_ROOT", Path(folder)):
            records = run_experiment(DATA, selected, plan, Path(folder) / "experiment",
                TestSettings(provider="mock", agent="mock", test_name="offline_fixture", model="reference_fixture_only"),
                factory_builder=lambda *_: lambda *_: JsonAgent(ReferenceFixture()), notify=lambda _: None)
            self.assertTrue(all(r["status"] == "SUCCEEDED" for r in records), records)
            self.assertTrue(all(r["grade"]["exact_match"] for r in records), records)
            self.assertEqual(sum(r["http_calls"] for r in records), 0)
            self.assertEqual(len({r["initial_snapshot_sha256"] for r in records}), 1)
            off, on = sorted(records, key=lambda r: r["mode"])
            self.assertEqual(off["memory_hits"], 0)
            self.assertEqual(off["memory_writes"], 0)
            self.assertGreater(on["relevant_memory_hits"], 0)
            self.assertEqual(summarize(records)["paired"]["exact_rate_delta_percentage_points"], 0)
            databases = list((Path(folder) / "experiment").glob("memory-*.sqlite"))
            self.assertEqual(len(databases), 2)
            self.assertNotEqual(databases[0], databases[1])


if __name__ == "__main__":
    unittest.main()
