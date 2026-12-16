#!/usr/bin/env python3
"""Aggregate existing AgentLab evaluation evidence into report-ready JSON/Markdown."""
from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import subprocess
from datetime import datetime, timezone
from math import comb
from pathlib import Path

RERUN_FILES = (
    "docs/evidence/software-rerun-20261211-v6.json",
    "docs/evidence/newsroom-rerun-20261211-net.json",
    "docs/evidence/fund-rerun-20261211-net.json",
)
MEMORY_SUMMARY = "docs/evidence/memory-ab-real-20261118/summary.json"
MEMORY_PAIRS = "docs/evidence/memory-ab-real-20261118/paired-results.csv"
DEFAULT_TEST_REPORT = "docs/evidence/extended-reliability-regression.json"


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def mean(values):
    return statistics.mean(values) if values else None


def percentile_nearest_rank(values, p):
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, math.ceil(p * len(ordered)) - 1)
    return ordered[min(index, len(ordered) - 1)]


def stats(values):
    return {
        "count": len(values),
        "mean": mean(values),
        "median": statistics.median(values) if values else None,
        "p95": percentile_nearest_rank(values, 0.95),
        "min": min(values) if values else None,
        "max": max(values) if values else None,
    }


def git_commit(root: Path):
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True,
            text=True, encoding="utf-8", errors="replace", check=True,
        )
        return completed.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def collect_reruns(root: Path):
    rows = []
    sources = []
    for relative in RERUN_FILES:
        path = root / relative
        if not path.is_file():
            raise FileNotFoundError(f"Missing evidence file: {relative}")
        data = read_json(path)
        sources.append(relative)
        for scenario, payload in data.get("scenarios", {}).items():
            for task_key, task in payload.get("tasks", {}).items():
                metrics = task.get("metrics") or {}
                rows.append({
                    "scenario": scenario,
                    "task": str(task_key),
                    "run_id": task.get("run_id") or metrics.get("run_id"),
                    "status": task.get("status") or metrics.get("status"),
                    "node_count": metrics.get("node_count", 0),
                    "terminal_node_count": metrics.get("terminal_node_count", 0),
                    "succeeded_node_count": metrics.get("succeeded_node_count", 0),
                    "revision_count": metrics.get("revision_count", 0),
                    "execution_count": metrics.get("execution_count", 0),
                    "total_elapsed_seconds": metrics.get("total_elapsed_seconds"),
                    "active_elapsed_seconds": metrics.get("active_elapsed_seconds"),
                    "human_wait_elapsed_seconds": metrics.get("human_wait_elapsed_seconds"),
                })
    return rows, sources


def aggregate_tasks(rows):
    terminal_statuses = {"SUCCEEDED", "FAILED", "CANCELLED"}
    terminal = [r for r in rows if r["status"] in terminal_statuses]
    succeeded = [r for r in terminal if r["status"] == "SUCCEEDED"]
    first_pass = [r for r in succeeded if int(r["revision_count"] or 0) == 0]
    terminal_nodes = sum(int(r["terminal_node_count"] or 0) for r in terminal)
    succeeded_nodes = sum(int(r["succeeded_node_count"] or 0) for r in terminal)
    revisions = [int(r["revision_count"] or 0) for r in terminal]
    executions = [int(r["execution_count"] or 0) for r in terminal]
    total_time = [float(r["total_elapsed_seconds"]) for r in terminal if r["total_elapsed_seconds"] is not None]
    active_time = [float(r["active_elapsed_seconds"]) for r in terminal if r["active_elapsed_seconds"] is not None]
    human_wait = [float(r["human_wait_elapsed_seconds"]) for r in terminal if r["human_wait_elapsed_seconds"] is not None]

    by_scenario = {}
    for scenario in sorted({r["scenario"] for r in rows}):
        subset = [r for r in terminal if r["scenario"] == scenario]
        by_scenario[scenario] = {
            "tasks": len(subset),
            "succeeded": sum(r["status"] == "SUCCEEDED" for r in subset),
            "completion_rate": mean([r["status"] == "SUCCEEDED" for r in subset]),
            "succeeded_nodes": sum(int(r["succeeded_node_count"] or 0) for r in subset),
            "terminal_nodes": sum(int(r["terminal_node_count"] or 0) for r in subset),
            "mean_active_seconds": mean([float(r["active_elapsed_seconds"]) for r in subset if r["active_elapsed_seconds"] is not None]),
            "mean_human_wait_seconds": mean([float(r["human_wait_elapsed_seconds"]) for r in subset if r["human_wait_elapsed_seconds"] is not None]),
            "total_revisions": sum(int(r["revision_count"] or 0) for r in subset),
        }

    return {
        "task_total": len(rows),
        "task_terminal": len(terminal),
        "task_succeeded": len(succeeded),
        "task_completion_rate": len(succeeded) / len(terminal) if terminal else None,
        "first_pass_succeeded": len(first_pass),
        "first_pass_rate": len(first_pass) / len(terminal) if terminal else None,
        "subtask_attempted": sum(int(r["node_count"] or 0) for r in terminal),
        "subtask_terminal": terminal_nodes,
        "subtask_succeeded": succeeded_nodes,
        "subtask_completion_rate": succeeded_nodes / terminal_nodes if terminal_nodes else None,
        "total_revisions": sum(revisions),
        "mean_revisions": mean(revisions),
        "revision_affected_rate": mean([v > 0 for v in revisions]),
        "total_executions": sum(executions),
        "mean_executions": mean(executions),
        "timing": {
            "total_elapsed_seconds": stats(total_time),
            "active_elapsed_seconds": stats(active_time),
            "human_wait_elapsed_seconds": stats(human_wait),
        },
        "by_scenario": by_scenario,
    }


def mcnemar_exact_p(b, c):
    n = b + c
    if n == 0:
        return 1.0
    tail = sum(comb(n, k) for k in range(min(b, c) + 1)) / (2 ** n)
    return min(1.0, 2 * tail)


def aggregate_memory(root: Path):
    summary = read_json(root / MEMORY_SUMMARY)
    off = summary["arms"]["off"]
    on = summary["arms"]["on"]
    rows = list(csv.DictReader((root / MEMORY_PAIRS).open(encoding="utf-8", newline="")))
    on_wins = sum(int(float(r["on_minus_off_exact"])) > 0 for r in rows)
    off_wins = sum(int(float(r["on_minus_off_exact"])) < 0 for r in rows)
    ties = len(rows) - on_wins - off_wins
    time_deltas = [float(r["on_seconds"]) - float(r["off_seconds"]) for r in rows]
    off_exact = sum(r["off_exact"].strip().lower() == "true" for r in rows)
    on_exact = sum(r["on_exact"].strip().lower() == "true" for r in rows)
    fields = (
        "attempted", "objective_exact_rate", "graph_success_rate", "false_accepts",
        "mean_revisions", "mean_execution_count", "mean_active_seconds", "http_calls",
        "prompt_tokens", "completion_tokens", "memory_hits", "relevant_memory_hits",
    )
    return {
        "sources": [MEMORY_SUMMARY, MEMORY_PAIRS],
        "arms": {"off": {k: off.get(k) for k in fields}, "on": {k: on.get(k) for k in fields}},
        "deltas": {
            "objective_exact_rate_percentage_points": 100 * (on["objective_exact_rate"] - off["objective_exact_rate"]),
            "graph_success_rate_percentage_points": 100 * (on["graph_success_rate"] - off["graph_success_rate"]),
            "false_accepts": on["false_accepts"] - off["false_accepts"],
            "mean_revisions": on["mean_revisions"] - off["mean_revisions"],
            "mean_active_seconds": on["mean_active_seconds"] - off["mean_active_seconds"],
            "http_calls": on["http_calls"] - off["http_calls"],
            "prompt_tokens": on["prompt_tokens"] - off["prompt_tokens"],
            "completion_tokens": on["completion_tokens"] - off["completion_tokens"],
        },
        "paired": {
            "complete_pairs": len(rows),
            "off_exact_count": off_exact,
            "on_exact_count": on_exact,
            "off_exact_rate": off_exact / len(rows) if rows else None,
            "on_exact_rate": on_exact / len(rows) if rows else None,
            "on_wins": on_wins,
            "off_wins": off_wins,
            "ties": ties,
            "exact_mcnemar_p_two_sided": mcnemar_exact_p(on_wins, off_wins),
            "paired_on_minus_off_seconds": stats(time_deltas),
        },
        "interpretation": "Descriptive result only: not proof of a stable speed or correctness gain.",
    }


def aggregate_tests(root: Path, report_relative: str):
    path = root / report_relative
    if not path.is_file():
        return {"source": report_relative, "available": False}
    report = read_json(path)
    skipped = report.get("skipped") or []
    return {
        "source": report_relative,
        "available": True,
        "status": report.get("status"),
        "tests_run": report.get("tests_run"),
        "passed": report.get("passed"),
        "skipped": len(skipped) if isinstance(skipped, list) else skipped,
        "failures": len(report.get("failures") or []),
        "errors": len(report.get("errors") or []),
        "elapsed_seconds": report.get("elapsed_seconds"),
        "source_commit": report.get("commit") or report.get("code_commit") or "not recorded",
    }


def pct(value):
    return "N/A" if value is None else f"{100 * value:.2f}%"


def num(value, digits=2):
    return "N/A" if value is None else f"{value:.{digits}f}"


def render_markdown(result):
    tasks = result["evaluation"]
    memory = result["memory"]
    tests = result["tests"]
    lines = [
        "# AgentLab Final Metrics Summary", "",
        "> Provenance: this file aggregates existing repository evidence. "
        "The generating script does not run model tasks or create new model benchmark results.", "",
        f"- Aggregation code commit: `{result['commit']}`",
        "- New model runs performed by this script: No",
        f"- Existing task evidence sources: {', '.join(result['rerun_sources'])}",
        "", "## 1. Six-task rerun evidence", "",
        "| Scenario | Task | Status | Nodes succeeded/terminal | Revisions | Active (s) | Total (s) | Human wait (s) |",
        "|---|---:|---|---:|---:|---:|---:|---:|",
    ]
    for row in result["task_rows"]:
        lines.append(
            f"| {row['scenario']} | {row['task']} | {row['status']} | "
            f"{row['succeeded_node_count']}/{row['terminal_node_count']} | {row['revision_count']} | "
            f"{num(row['active_elapsed_seconds'])} | {num(row['total_elapsed_seconds'])} | "
            f"{num(row['human_wait_elapsed_seconds'])} |"
        )
    lines += [
        "", "### Aggregate", "",
        f"- Task completion rate: {tasks['task_succeeded']}/{tasks['task_terminal']} = {pct(tasks['task_completion_rate'])}",
        f"- Subtask completion rate: {tasks['subtask_succeeded']}/{tasks['subtask_terminal']} = {pct(tasks['subtask_completion_rate'])}",
        f"- First-pass success rate (no revision): {tasks['first_pass_succeeded']}/{tasks['task_terminal']} = {pct(tasks['first_pass_rate'])}",
        f"- Mean revisions: {num(tasks['mean_revisions'])}; affected-task rate: {pct(tasks['revision_affected_rate'])}",
        f"- Mean execution attempts: {num(tasks['mean_executions'])}",
        f"- Active time mean / median / P95: {num(tasks['timing']['active_elapsed_seconds']['mean'])} / {num(tasks['timing']['active_elapsed_seconds']['median'])} / {num(tasks['timing']['active_elapsed_seconds']['p95'])} s",
        f"- Human wait time mean: {num(tasks['timing']['human_wait_elapsed_seconds']['mean'])} s",
        "", "## 2. Memory on/off comparison", "",
        "| Metric | off | on | on - off |", "|---|---:|---:|---:|",
        f"| Objective exact rate | {pct(memory['arms']['off']['objective_exact_rate'])} | {pct(memory['arms']['on']['objective_exact_rate'])} | {memory['deltas']['objective_exact_rate_percentage_points']:+.2f} pp |",
        f"| Graph success rate | {pct(memory['arms']['off']['graph_success_rate'])} | {pct(memory['arms']['on']['graph_success_rate'])} | {memory['deltas']['graph_success_rate_percentage_points']:+.2f} pp |",
        f"| False accepts | {memory['arms']['off']['false_accepts']} | {memory['arms']['on']['false_accepts']} | {memory['deltas']['false_accepts']:+d} |",
        f"| Mean revisions | {num(memory['arms']['off']['mean_revisions'], 3)} | {num(memory['arms']['on']['mean_revisions'], 3)} | {memory['deltas']['mean_revisions']:+.3f} |",
        f"| Mean active seconds | {num(memory['arms']['off']['mean_active_seconds'])} | {num(memory['arms']['on']['mean_active_seconds'])} | {memory['deltas']['mean_active_seconds']:+.2f} |",
        f"| HTTP calls | {memory['arms']['off']['http_calls']} | {memory['arms']['on']['http_calls']} | {memory['deltas']['http_calls']:+d} |",
        f"| Prompt tokens | {memory['arms']['off']['prompt_tokens']} | {memory['arms']['on']['prompt_tokens']} | {memory['deltas']['prompt_tokens']:+d} |",
        f"| Completion tokens | {memory['arms']['off']['completion_tokens']} | {memory['arms']['on']['completion_tokens']} | {memory['deltas']['completion_tokens']:+d} |",
        "",
        f"- Paired answers: {memory['paired']['complete_pairs']} pairs; on wins / off wins / ties = {memory['paired']['on_wins']} / {memory['paired']['off_wins']} / {memory['paired']['ties']}",
        f"- Exact matches: off {memory['paired']['off_exact_count']}/24 vs on {memory['paired']['on_exact_count']}/24",
        f"- Exact two-sided McNemar p = {memory['paired']['exact_mcnemar_p_two_sided']:.4f}",
        f"- Mean paired active-time difference (on - off): {num(memory['paired']['paired_on_minus_off_seconds']['mean'])} s (descriptive only)",
        f"- Interpretation boundary: {memory['interpretation']}",
        "", "## 3. Test evidence", "",
    ]
    if tests.get("available"):
        lines += [
            f"- Source: `{tests['source']}`",
            f"- Status: {tests.get('status')}; tests_run={tests.get('tests_run')}, passed={tests.get('passed')}, skipped={tests.get('skipped')}, failures={tests.get('failures')}, errors={tests.get('errors')}",
            f"- Elapsed: {num(tests.get('elapsed_seconds'))} s",
            f"- Source commit: {tests.get('source_commit')}. If not recorded, rerun the reliability suite on the final frozen commit before final submission.",
        ]
    else:
        lines.append(f"- Test report not found: `{tests.get('source')}`")
    lines += [
        "", "## 4. Definitions", "",
        "- Task completion rate: succeeded tasks / (succeeded + failed + cancelled); waiting tasks are reported separately.",
        "- Subtask completion rate: succeeded nodes / terminal nodes.",
        "- First-pass success rate: succeeded tasks with revision_count == 0 / terminal tasks.",
        "- Total time, active time and human wait time are reported separately.",
        "- This script does not call models; conclusions require run evidence and independent verification.", "",
    ]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--test-report", default=DEFAULT_TEST_REPORT)
    parser.add_argument("--output-dir", type=Path, default=None)
    args = parser.parse_args()
    root = args.root.resolve()
    output_dir = (args.output_dir or root / "docs/evidence").resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    task_rows, sources = collect_reruns(root)
    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "commit": git_commit(root),
        "rerun_sources": sources,
        "evidence_scope": "aggregate_existing_artifacts_only",
        "new_model_runs_performed": False,
        "task_rows": task_rows,
        "evaluation": aggregate_tasks(task_rows),
        "memory": aggregate_memory(root),
        "tests": aggregate_tests(root, args.test_report),
    }
    json_path = output_dir / "final-metrics-summary.json"
    md_path = output_dir / "final-metrics-summary.md"
    json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(render_markdown(result), encoding="utf-8")
    print(json.dumps({"json": str(json_path), "markdown": str(md_path)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
