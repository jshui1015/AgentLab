"""Human-facing memory traces and isolated scripted or real-model comparisons."""
import hashlib
import json
import re
import shutil
from collections import Counter
from html import escape
from pathlib import Path
from uuid import uuid4

from src.agents.json_agent import JsonAgent
from src.application import runs
from src.config import Settings
from src.application.test_model import RequestBudget, load_test_settings, test_agent_factory
from src.memory import MemoryStore


DEFAULT_LESSON = "Read the current input. Count words case-insensitively and independently check empty inputs and repeated words."
PLAN = {"subtasks": [
    {"id": "count", "goal": "Count words in the current text and write an English report.",
     "capability": "coder", "dependencies": [], "inputs": ["input.txt"], "outputs": ["report.md"],
     "acceptance_criteria": ["Count words case-insensitively from the provided text."]},
    {"id": "review", "goal": "Independently check the word counts against the input.",
     "capability": "verifier", "dependencies": ["count"], "inputs": ["input.txt", "report.md"],
     "outputs": [], "acceptance_criteria": ["The report matches the current input."]},
]}


def _action(name, **arguments):
    return json.dumps({"name": name, "arguments": arguments}, ensure_ascii=False)


class ScriptedMemoryClient:
    """Deterministic transport for the demo, not an LLM or evidence of improvement.

    It reads the actual runtime context and tool observations. Both modes solve
    the same task; memory presence is annotated rather than manufacturing a
    failed baseline or a guaranteed quality gain.
    """

    def complete(self, messages):
        system = messages[0]["content"]
        if "只决定是否接受" in system:
            return _action("accept_task")
        if '"subtasks"' in system or "coordinate as" in system:
            plan = json.loads(json.dumps(PLAN))
            request = next((json.loads(m["content"]).get("original_user_request", "")
                            for m in reversed(messages) if m["role"] == "user" and
                            m["content"].lstrip().startswith('{"goal"')), "")
            if request:
                plan["requirement_ledger"] = [{"id": "R1", "requirement": "Count text and report",
                    "origin": "user_request", "source_quote": request, "critical": True,
                    "material_assumption": False,
                    "acceptance_criteria": [PLAN["subtasks"][0]["acceptance_criteria"][0]]}]
            return json.dumps(plan)
        payloads = []
        actions = []
        for message in messages:
            try:
                value = json.loads(message["content"])
            except (ValueError, TypeError):
                continue
            if not isinstance(value, dict):
                continue
            if message["role"] == "user":
                payloads.append(value)
            elif message["role"] == "assistant" and "name" in value:
                actions.append(value)
        if "独立文档Verifier" in system:
            files = {}
            for payload in payloads:
                files.update(payload.get("files", {}))
            counts = Counter(re.findall(r"\w+", files.get("input.txt", "").lower()))
            report = files.get("report.md", "")
            passed = bool(counts) and all(f"{word}: {count}" in report for word, count in counts.items())
            return _action("finish", passed=passed, feedback="Scripted check compared report counts with the current input.")
        if not any(item["name"] == "read_file" for item in actions):
            return _action("read_file", path="input.txt")
        if not any(item["name"] == "write_file" for item in actions):
            observed = next((item["last_result"]["output"] for item in reversed(payloads)
                             if (item.get("last_result") or {}).get("success")), "")
            counts = Counter(re.findall(r"\w+", observed.lower()))
            memories = [memory for item in payloads
                        for memory in item.get("memory_context", {}).get("memories", [])]
            report = "# Word counts\n\n" + "\n".join(f"{word}: {count}" for word, count in sorted(counts.items()))
            report += f"\n\nMemory context received: {len(memories)}.\n"
            return _action("write_file", path="report.md", content=report)
        return _action("finish")


def demo_agent_factory(*_):
    return JsonAgent(ScriptedMemoryClient())


def memory_trace(run_id):
    """Read curated memory state only; never expose full private checkpoints."""
    saved = runs.read_run_checkpoint(run_id)
    state = saved.get("memory", {})
    return {
        "run_id": run_id, "mode": state.get("mode", saved["metadata"]["task"].get("memory_mode", "off")),
        "retrievals": [{key: row[key] for key in ("actor_id", "subtask_id", "stage", "attempt", "items")}
                       for row in state.get("retrievals", {}).values()],
        "writes": [{"actor_id": row["actor_id"], "memory_id": row["memory_id"],
                    "outcome": row["experience"]["outcome"], "summary": row["experience"]["summary"],
                    "feedback": row["experience"].get("feedback_summary", "")}
                   for row in state.get("writes", {}).values()],
        "errors": state.get("errors", []),
        "events": [event for event in saved.get("run_events", []) if event["event_type"].startswith("memory.")],
    }


def trace_markdown(trace):
    lines = [f"**Memory: {trace['mode']} · run `{trace['run_id']}`**"]
    if trace["mode"] == "off":
        lines.append("Memory is off. This run skipped retrieval and experience storage.")
    for row in trace["retrievals"]:
        lines.append(f"\n**{escape(row['actor_id'])} · {escape(row['stage'])} · {len(row['items'])} experiences retrieved**")
        for item in row["items"]:
            lines.append(f"- Source run `{escape(item['source_task_id'])}` — {escape(item['summary'])}")
    for row in trace["writes"]:
        lines.append(f"- Saved experience — {escape(row['actor_id'])} / {escape(row['outcome'])} / `{row['memory_id'] or 'pending'}`")
    labels = {"memory.retrieved": "Retrieved experience", "memory.context.injected": "Injected memory into context",
              "memory.decision.observed": "Observed actions", "memory.recorded": "Saved experience",
              "memory.error": "Memory backend error"}
    if trace["events"]:
        lines.append("\n**Activity Log**")
        for event in trace["events"]:
            detail = ", ".join(event["data"].get("actions", []))
            lines.append(f"- {event['seq']} · {escape(event['actor_id'])} · "
                         f"{labels.get(event['event_type'], event['event_type'])} {escape(detail)}")
    if trace["errors"]:
        lines.append("\n**The memory backend reported errors. Exclude this run when assessing memory effectiveness.**")
    return "\n".join(lines)


def compare_demo(lesson=DEFAULT_LESSON, execution="scripted_offline"):
    """Yield an auditable study through the same application/Graph path."""
    if execution not in {"scripted_offline", "deepseek_test"}:
        raise ValueError("Unknown comparison mode")
    settings = load_test_settings(runs.PROJECT_ROOT) if execution == "deepseek_test" else Settings()
    if execution == "deepseek_test" and not settings.api_key:
        raise ValueError("Set NLP_TEST_API_KEY in your local .env file before running a live test.")
    study_id = uuid4().hex
    directory = runs.PROJECT_ROOT / "runs/memory-lab" / study_id
    directory.mkdir(parents=True)
    task_dir = runs.PROJECT_ROOT / "tasks/generated/memory-lab" / study_id
    task_dir.mkdir(parents=True)
    (task_dir / "input.txt").write_text("Agent agent memory\n", encoding="utf-8")
    task_file = task_dir / "task.json"
    goal = ("Report-only delivery. Read input.txt and count the total words and each word's frequency "
        "case-insensitively. Save an English report.md with the counting convention and results. "
        "Deliver only report.md; independently check the counts against input.txt. "
        "For this small controlled test use exactly one coder subtask to read and write the report "
        "and one final verifier subtask. Do not split analysis into an extra node.")
    task_file.write_text(json.dumps({"name": "memory_lab", "goal": goal,
        "original_user_request": goal, "requirement_tracking": True,
        "inputs": {"input.txt": "input.txt"}, "outputs": ["report.md"], "validator": "agent"}))
    seed = directory / "initial.sqlite"
    memory_id = MemoryStore(seed).record_experience("coder", {
        "task_id": "human-example-" + study_id, "subtask_id": "example", "attempt": 1,
        "role": "coder", "outcome": "FAILED", "validation_scope": "unverified",
        "topics": ["text", "testing"], "summary": lesson,
        "feedback_summary": "Human-provided example for an isolated wiring test; not an automatically learned experience.",
    })
    study = {"study_id": study_id, "execution": execution, "real_model_calls": 0,
             "model": settings.model or "scripted", "test_profile": getattr(settings, "test_name", None),
             "initial_snapshot_sha256": hashlib.sha256(seed.read_bytes()).hexdigest(),
             "example_memory_id": memory_id, "runs": [],
             "controls": {"max_workers": 1, "max_revisions": 0, "request_limit_per_group": 12,
                          "output_token_limit_per_call": 2048,
                          "team": ["supervisor", "coder", "verifier"]},
             "interpretation": "One paired example with a human-provided memory; it cannot establish a general performance gain."}
    rows = []
    yield "Step 1 of 3. Example experience saved and initial snapshot frozen. Running with memory off.", rows, "", study
    for mode in ("off", "on"):
        database = directory / (mode + ".sqlite")
        shutil.copyfile(seed, database)
        budget = RequestBudget()
        factory = test_agent_factory(settings, budget) if execution == "deepseek_test" else demo_agent_factory
        team = {actor: {"role": actor, "title": actor, "prompt": "Perform your assigned role."}
                for actor in ("supervisor", "coder", "verifier")}
        result = runs.start_run(task_file, max_revisions=0, max_workers=1, memory_mode=mode, scenario_roles=team,
                                memory_path=database, _agent_factory=factory, _settings=settings)
        identity = result["run_id"]
        trace = memory_trace(identity)
        metrics = runs.get_run_metrics(identity)
        retrievals = sum(len(row["items"]) for row in trace["retrievals"])
        rows.append([mode, result["status"], metrics["succeeded_node_count"],
                     metrics["execution_count"], retrievals, len(trace["writes"]),
                     round(metrics["active_elapsed_seconds"] or 0, 3)])
        entry = {"run_id": identity, "mode": mode, "status": result["status"],
                 "trace": trace, "metrics": metrics, "report": (Path(result["workspace"]) / "report.md").read_text()
                 if result["status"] == "SUCCEEDED" else result.get("error", "Run failed")}
        entry["failure_reasons"] = [body.get("feedback") or body.get("error")
                                    for body in result.get("results", {}).values()
                                    if body.get("success") is False and (body.get("feedback") or body.get("error"))]
        if result.get("error"):
            entry["failure_reasons"].append(result["error"])
        entry["request_budget"] = budget.snapshot()
        study["real_model_calls"] += len(budget.calls)
        study["runs"].append(entry)
        yield ("Step 2 of 3. The memory-off run has finished. Running with memory on using the same initial snapshot." if mode == "off"
               else "Step 3 of 3. Both runs have finished. Review retrieval, context injection, actions, and saved experiences below. One comparison cannot establish a quality gain."), rows, trace_markdown(trace), study
    (directory / "comparison.json").write_text(json.dumps(study, ensure_ascii=False, indent=2), encoding="utf-8")


def load_comparison(study_id):
    """Replay saved evidence without making model calls or resuming runs."""
    if not re.fullmatch(r"[0-9a-f]{32}", study_id.strip()):
        raise ValueError("Enter a 32-character lowercase hexadecimal experiment ID.")
    study = json.loads((runs.PROJECT_ROOT / "runs/memory-lab" / study_id.strip() / "comparison.json").read_text())
    rows = []
    traces = []
    for entry in study["runs"]:
        trace, metrics = entry["trace"], entry["metrics"]
        rows.append([entry["mode"], entry["status"], metrics["succeeded_node_count"],
                     metrics["execution_count"], sum(len(r["items"]) for r in trace["retrievals"]),
                     len(trace["writes"]), round(metrics["active_elapsed_seconds"] or 0, 3)])
        traces.append(trace_markdown(trace))
    label = "Live DeepSeek Test" if study["execution"] == "deepseek_test" else "Offline Script"
    phase = (f"Loaded {label} · Model `{study['model']}` · {study['real_model_calls']} recorded API requests. "
             "Replay uses saved results without API calls. A single comparison cannot establish a quality gain.")
    return phase, rows, "\n\n---\n\n".join(traces), study


def run_configured_task(task_path, enabled):
    settings = load_test_settings(runs.PROJECT_ROOT)
    if settings.provider not in {"hkgai", "deepseek"} or not settings.api_key:
        raise ValueError("Set NLP_TEST_API_KEY in your local .env file to run a live test. Regular chat uses separate credentials.")
    result = runs.start_run(task_path, memory_mode="on" if enabled else "off", _settings=settings,
                            _agent_factory=test_agent_factory(settings),
                            memory_path=runs.PROJECT_ROOT / "runs/memory-tests/experiences.sqlite")
    trace = memory_trace(result["run_id"])
    return result["run_id"], trace_markdown(trace), trace
