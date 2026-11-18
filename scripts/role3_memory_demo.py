"""Offline, synthetic role-3 backend/adapter acceptance; never calls a model."""
import argparse
import json
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.memory import MemoryStore
from src.orchestration.graph_memory import GraphMemory
from src.orchestration.models import Task
from src.orchestration.run_events import RunClock


def run_demo():
    with tempfile.TemporaryDirectory(prefix="agentlab-memory-demo-") as folder:
        path = Path(folder) / "experiences.sqlite"
        store = MemoryStore(path)
        failed = {"task_id": "synthetic-task-a", "subtask_id": "statistics", "attempt": 1,
                  "role": "coder", "outcome": "FAILED", "validation_scope": "final",
                  "topics": ["text", "testing"], "summary": "Handle empty input before computing averages.",
                  "feedback_summary": "Independent empty-input test raised a division error.",
                  "applicability": "Statistics tasks; verify current acceptance conditions."}
        fixed = {**failed, "attempt": 2, "outcome": "SUCCEEDED",
                 "summary": "Add an empty-input branch and verify it with an independent test.",
                 "feedback_summary": "Independent empty and non-empty input tests passed."}
        failed_id = store.record_experience("dev-a", failed)
        fixed_id = store.record_experience("dev-a", fixed)
        replay_id = store.record_experience("dev-a", fixed)
        reopened = MemoryStore(path)
        task = Task("New statistics task", Path(folder), id="synthetic-task-b", memory_mode="on")
        clock = RunClock(task.id)
        adapter = GraphMemory(task, clock, reopened, "src.memory")
        context = adapter.context("dev-a", "coder", "text testing", node_id="statistics-b")
        cross_actor = reopened.retrieve_memory("dev-b", "coder", "text testing")
        checks = {
            "persistent_store_reopened": len(context["memories"]) == 2,
            "failure_and_fix_have_separate_ids": failed_id != fixed_id,
            "replay_returns_original_id": fixed_id == replay_id,
            "same_role_other_actor_sees_no_memory": cross_actor == [],
            "source_task_is_preserved": all(row["source_task_id"] == "synthetic-task-a" for row in context["memories"]),
            "adapter_injects_both_experiences": {row["id"] for row in context["memories"]} == {failed_id, fixed_id},
            "adapter_reports_no_errors": adapter.state["errors"] == [],
            "unrelated_query_returns_no_memory": reopened.retrieve_memory("dev-a", "coder", "photovoltaic") == [],
        }
        return {"scope": "synthetic_backend_and_adapter_contract_only", "model_calls": 0,
                "checks": checks, "all_checks_passed": all(checks.values()),
                "retrieved_memory": context["memories"],
                "event_types": [event["event_type"] for event in clock.events],
                "limitations": ["Application Graph lifecycle is not wired to memory in this stage.",
                                "No real-model behavior or memory benefit is established by this demo."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Optional JSON evidence file")
    args = parser.parse_args()
    result = run_demo()
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    print(text, end="")
    return 0 if result["all_checks_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
