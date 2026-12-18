"""Reproducible runner for memory-ab-v2 (pilot, organic Source Task A, and 30-pair / 60-run formal A/B).

Never modifies generated code, never hand-writes answers into memory, preserves all failures,
and checkpoints after every single run so partial progress is never lost.
"""
import argparse
import hashlib
import json
import os
import random
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path
from time import monotonic

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.memory_ab_v2.graders import detect_observable_adoption, grade_variant
from benchmarks.memory_ab_v2.tasks_spec import FAMILIES, SOURCE_TASKS_A, TARGET_VARIANTS
from src.application import human_requests, memory_lab, runs
from src.application.test_model import RequestBudget, TestSettings, test_agent_factory
from src.config import load_settings
from src.memory import MemoryStore


TEAM = {
    "supervisor": {
        "role": "supervisor",
        "title": "supervisor",
        "prompt": "Plan concisely: create one coder subtask and one independent final verifier.",
        "tools": ["delegate_task"],
    },
    "coder": {
        "role": "coder",
        "title": "coder",
        "prompt": "Read declared inputs and produce the exact requested deliverables carefully.",
        "tools": ["read_file", "write_file", "update_file", "run_python"],
    },
    "verifier": {
        "role": "verifier",
        "title": "verifier",
        "prompt": "Independently check all deliverables against every requirement in the task goal.",
        "tools": ["run_python"],
    },
}


def _git_meta():
    try:
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip())
        return commit, dirty
    except Exception:
        return "unknown", None


def _load_deepseek_settings():
    s = load_settings(ROOT)
    if not s.api_key or s.provider != "deepseek":
        raise SystemExit("DeepSeek LLM_API_KEY not configured in .env")
    return TestSettings(
        test_name="deepseek_memory_ab_v2",
        provider="deepseek",
        base_url=s.base_url or "https://api.deepseek.com",
        model=s.model or "deepseek-flash",
        api_key=s.api_key,
    )


def _write_task_json(directory: Path, name: str, goal: str, inputs: dict, outputs: list):
    directory.mkdir(parents=True, exist_ok=True)
    input_map = {}
    for fname, content in (inputs or {}).items():
        (directory / fname).write_text(content, encoding="utf-8")
        input_map[fname] = fname
    task_path = directory / "task.json"
    task_path.write_text(
        json.dumps(
            {
                "name": name,
                "goal": goal,
                "original_user_request": goal,
                "requirement_tracking": True,
                "inputs": input_map,
                "outputs": list(outputs),
                "validator": "agent",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return task_path


def _sha256_file(path: Path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def _classify_run_failure(status: str, error_text: str, grade: dict):
    low = (error_text or "").lower()
    api_markers = (
        "429", "rate", "timeout", "connection", "deepseek http",
        "余额", "quota", "连接失败", "超时", "网络", "限流", "额度",
    )
    if status == "SETUP_ERROR":
        if any(k in low for k in api_markers):
            return "api_or_network"
        return "setup_error"
    if status != "SUCCEEDED":
        if "预算已用完" in (error_text or "") or "budget" in low:
            return "budget_exhausted"
        if any(k in low for k in api_markers):
            return "api_or_network"
        return "graph_failure"
    if not grade["all_passed"]:
        return "grader_failure"
    return "none"


def _read_generation_stats(workspace: Path | None):
    if not workspace or not (workspace / "observability.sqlite").is_file():
        return None
    try:
        con = sqlite3.connect(str(workspace / "observability.sqlite"))
        try:
            rows = [
                json.loads(r[0])
                for r in con.execute("SELECT data FROM observations WHERE kind = ?", ("generation",))
                if r and r[0]
            ]
        finally:
            con.close()
        return {
            "http_calls": len(rows),
            "prompt_tokens": sum(int(r.get("input_tokens") or 0) for r in rows),
            "completion_tokens": sum(int(r.get("output_tokens") or 0) for r in rows),
            "observed_models": sorted({str(r.get("model")) for r in rows if r.get("model")}),
        }
    except Exception:
        return None


def _run_one(task_path: Path, *, mode: str, memory_db: Path, settings: TestSettings,
             request_limit: int, output_tokens: int, max_revisions: int, variant_def: dict | None = None):
    budget = RequestBudget(request_limit, output_tokens)
    runtime_settings = load_settings(ROOT)
    started = monotonic()
    run_id = None
    error_text = ""
    status = "SETUP_ERROR"
    metrics = {}
    trace = {"retrievals": [], "writes": [], "errors": []}
    delivery_status = "FAILED"
    workspace = None
    auto_approvals = 0
    try:
        res = runs.start_run(
            task_path,
            max_revisions=max_revisions,
            max_workers=1,
            memory_mode=mode,
            memory_path=memory_db,
            scenario_roles=TEAM,
            _settings=runtime_settings,
            _agent_factory=test_agent_factory(settings, budget),
        )
        run_id = res.get("run_id")
        status = res.get("status", "FAILED")
        delivery_status = res.get("delivery_status", "FAILED")
        workspace = Path(res["workspace"]) if res.get("workspace") else None
        error_text = str(res.get("error") or "")
        # Auto-approve safe isolated run_python / workspace file approvals in unattended benchmark runs.
        while run_id and status == "WAITING_APPROVAL" and auto_approvals < 8:
            pending = human_requests.list_requests(run_id, status="PENDING")
            if not pending:
                break
            approved_any = False
            for req in pending:
                if req.get("kind") == "approval":
                    human_requests.decide_approval(
                        run_id,
                        req["id"],
                        "approve",
                        reason="benchmark_auto_approve_isolated_workspace",
                        reuse_safe_tests=True,
                    )
                    auto_approvals += 1
                    approved_any = True
            if not approved_any:
                break
            res = runs.resume_run(run_id)
            status = res.get("status", "FAILED")
            delivery_status = res.get("delivery_status", "FAILED")
            workspace = Path(res["workspace"]) if res.get("workspace") else workspace
            error_text = str(res.get("error") or "")
        if run_id:
            metrics = runs.get_run_metrics(run_id)
            trace = memory_lab.memory_trace(run_id)
    except Exception as exc:
        error_text = f"{type(exc).__name__}: {exc}"
    wall_seconds = round(monotonic() - started, 3)

    grade = (
        grade_variant(variant_def, workspace)
        if (variant_def and workspace and workspace.is_dir())
        else {
            "all_passed": False, "checks": {}, "passed_checks": 0, "total_checks": 0,
            "pass_rate": 0.0, "tests_executed": False, "test_count": 0,
            "errors": [error_text or "Missing workspace"],
        }
    )
    obs_gen = _read_generation_stats(workspace)
    calls = budget.snapshot()
    http_calls = obs_gen["http_calls"] if obs_gen and obs_gen["http_calls"] >= calls["http_calls"] else int(calls["http_calls"])
    prompt_tokens = obs_gen["prompt_tokens"] if obs_gen and obs_gen["prompt_tokens"] >= sum(c.get("prompt_tokens") or 0 for c in calls["calls"]) else sum(c.get("prompt_tokens") or 0 for c in calls["calls"])
    completion_tokens = obs_gen["completion_tokens"] if obs_gen and obs_gen["completion_tokens"] >= sum(c.get("completion_tokens") or 0 for c in calls["calls"]) else sum(c.get("completion_tokens") or 0 for c in calls["calls"])
    observed_models = obs_gen["observed_models"] if obs_gen else []
    injected_items = [
        item
        for r in (trace.get("retrievals") or ())
        if r.get("injected", True)
        for item in (r.get("items") or ())
    ]
    retrieved_items = [
        item
        for r in (trace.get("retrievals") or ())
        for item in (r.get("items") or ())
    ]
    adoption = (
        detect_observable_adoption(variant_def["family"], injected_items, workspace)
        if (variant_def and workspace and workspace.is_dir())
        else {"adopted": False, "signals": [], "scope_note": "No workspace"}
    )
    return {
        "run_id": run_id,
        "status": status,
        "delivery_status": delivery_status,
        "error": error_text[:400],
        "failure_category": _classify_run_failure(status, error_text, grade),
        "grade": grade,
        "active_seconds": round(float(metrics.get("active_elapsed_seconds") or wall_seconds), 3),
        "human_wait_seconds": round(float(metrics.get("human_wait_elapsed_seconds") or 0.0), 3),
        "total_seconds": round(float(metrics.get("total_elapsed_seconds") or wall_seconds), 3),
        "revisions": int(metrics.get("revision_count") or 0),
        "execution_count": int(metrics.get("execution_count") or 0),
        "auto_approvals": auto_approvals,
        "http_calls": http_calls,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "observed_models": observed_models,
        "retrieved": bool(retrieved_items),
        "retrieved_count": len(retrieved_items),
        "retrieved_ids": [i.get("id") for i in retrieved_items],
        "retrieved_sources": [i.get("source_task_id") for i in retrieved_items],
        "injected": bool(injected_items),
        "injected_summaries": [str(i.get("summary", ""))[:260] for i in injected_items],
        "observable_adoption": adoption,
        "memory_writes": len(trace.get("writes") or ()),
        "memory_errors": len(trace.get("errors") or ()),
    }


def run_pilot(out_dir: Path, settings: TestSettings, protocol: dict):
    pilot_dir = out_dir / "pilot"
    pilot_dir.mkdir(parents=True, exist_ok=True)
    v = TARGET_VARIANTS["doc_v2_segment_explicit"]
    task_path = _write_task_json(pilot_dir / "task", v["variant_id"], v["goal"], v["inputs"], v["outputs"])
    db = pilot_dir / "pilot_mem.sqlite"
    res = _run_one(
        task_path, mode="off", memory_db=db, settings=settings,
        request_limit=protocol["design"]["request_limit_per_run"],
        output_tokens=protocol["design"]["output_tokens_per_call"],
        max_revisions=protocol["design"]["max_revisions"],
        variant_def=v,
    )
    (pilot_dir / "pilot_result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("PILOT:", json.dumps({k: res[k] for k in ("run_id", "status", "delivery_status", "active_seconds", "http_calls", "grade")}, ensure_ascii=False), flush=True)


def run_sources(out_dir: Path, settings: TestSettings, protocol: dict):
    src_dir = out_dir / "sources"
    snap_dir = out_dir / "snapshots"
    src_dir.mkdir(parents=True, exist_ok=True)
    snap_dir.mkdir(parents=True, exist_ok=True)
    summary_path = src_dir / "source_tasks.json"
    existing = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.is_file() else {}

    for family in FAMILIES:
        if family in existing and (snap_dir / f"source_{family}.sqlite").is_file():
            print(f"SOURCE [{family}] already completed -> {existing[family]['run_id']}", flush=True)
            continue
        spec = SOURCE_TASKS_A[family]
        task_path = _write_task_json(src_dir / family, spec["name"], spec["goal"], spec["inputs"], spec["outputs"])
        db_path = snap_dir / f"source_{family}.sqlite"
        if db_path.exists():
            db_path.unlink()
        print(f"Running organic Source Task A for family={family}...", flush=True)
        res = _run_one(
            task_path, mode="on", memory_db=db_path, settings=settings,
            request_limit=protocol["design"]["request_limit_per_run"],
            output_tokens=protocol["design"]["output_tokens_per_call"],
            max_revisions=protocol["design"]["max_revisions"],
            variant_def=None,
        )
        store_stats = MemoryStore(db_path).stats() if db_path.is_file() else {"exists": False, "total": 0}
        existing[family] = {
            "source_id": spec["id"],
            "family": family,
            "run_id": res["run_id"],
            "status": res["status"],
            "revisions": res["revisions"],
            "organic_rework_occurred": res["revisions"] > 0,
            "active_seconds": res["active_seconds"],
            "http_calls": res["http_calls"],
            "memory_writes": res["memory_writes"],
            "snapshot_path": str(db_path.relative_to(ROOT).as_posix()),
            "snapshot_sha256": _sha256_file(db_path),
            "store_stats": store_stats,
        }
        summary_path.write_text(json.dumps(existing, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"SOURCE [{family}] DONE:", json.dumps({
            "run_id": res["run_id"], "status": res["status"], "revisions": res["revisions"],
            "memory_writes": res["memory_writes"], "sha256": (existing[family]["snapshot_sha256"] or "")[:12],
        }), flush=True)


def run_formal(out_dir: Path, settings: TestSettings, protocol: dict, *, repeats: int = 5):
    snap_dir = out_dir / "snapshots"
    source_meta = json.loads((out_dir / "sources" / "source_tasks.json").read_text(encoding="utf-8"))
    records_path = out_dir / "records.jsonl"
    done_keys = set()
    if records_path.is_file():
        for line in records_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            done_keys.add((r["variant_id"], r["repeat"], r["mode"]))

    commit, dirty = _git_meta()
    rng = random.Random(protocol["design"]["order_randomization_seed"])
    variant_ids = list(TARGET_VARIANTS.keys())
    schedule = []
    pair_idx = 0
    for repeat in range(1, repeats + 1):
        ordered_variants = list(variant_ids)
        rng.shuffle(ordered_variants)
        for vid in ordered_variants:
            pair_idx += 1
            pair_id = f"P{pair_idx:02d}"
            modes = ["off", "on"] if rng.random() < 0.5 else ["on", "off"]
            for order_pos, mode in enumerate(modes, 1):
                schedule.append({
                    "pair_id": pair_id,
                    "variant_id": vid,
                    "family": TARGET_VARIANTS[vid]["family"],
                    "task_class": TARGET_VARIANTS[vid]["task_class"],
                    "repeat": repeat,
                    "mode": mode,
                    "order_in_pair": order_pos,
                })

    meta = {
        "protocol": protocol,
        "code_commit": commit,
        "code_dirty": dirty,
        "provider": settings.provider,
        "model": settings.model,
        "model_version_note": "DeepSeek API serves a rolling alias ('deepseek-flash'); exact checkpoint weights are provider-managed.",
        "docker_available": False,
        "planned_pairs": len(schedule) // 2,
        "planned_runs": len(schedule),
        "schedule": schedule,
    }
    (out_dir / "run_manifest.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    task_root = out_dir / "formal_tasks"
    db_root = out_dir / "formal_dbs"
    db_root.mkdir(parents=True, exist_ok=True)

    completed = len(done_keys)
    total = len(schedule)
    print(f"Formal schedule: {total} runs ({total // 2} pairs), already completed: {completed}", flush=True)

    for idx, item in enumerate(schedule, 1):
        key = (item["variant_id"], item["repeat"], item["mode"])
        if key in done_keys:
            continue
        v = TARGET_VARIANTS[item["variant_id"]]
        family = item["family"]
        src_snap = snap_dir / f"source_{family}.sqlite"
        expected_sha = source_meta[family]["snapshot_sha256"]
        trial_db = db_root / f"{item['pair_id']}_{item['variant_id']}_r{item['repeat']}_{item['mode']}.sqlite"
        if trial_db.exists():
            trial_db.unlink()
        shutil.copyfile(src_snap, trial_db)
        actual_sha = _sha256_file(trial_db)
        assert actual_sha == expected_sha, f"Snapshot hash mismatch for {family}"

        task_path = _write_task_json(
            task_root / f"{item['pair_id']}_{item['mode']}",
            f"{item['variant_id']}-r{item['repeat']}-{item['mode']}",
            v["goal"],
            v["inputs"],
            v["outputs"],
        )
        res = _run_one(
            task_path,
            mode=item["mode"],
            memory_db=trial_db,
            settings=settings,
            request_limit=protocol["design"]["request_limit_per_run"],
            output_tokens=protocol["design"]["output_tokens_per_call"],
            max_revisions=protocol["design"]["max_revisions"],
            variant_def=v,
        )
        # Verify off-arm never mutated its DB snapshot
        off_db_unchanged = (_sha256_file(trial_db) == expected_sha) if item["mode"] == "off" else None
        record = {
            **item,
            "code_commit": commit,
            "model": settings.model,
            "initial_snapshot_sha256": expected_sha,
            "off_db_unchanged": off_db_unchanged,
            **res,
        }
        with records_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        done_keys.add(key)
        completed += 1
        print(
            f"[{completed}/{total}] {item['pair_id']} {item['variant_id']} r{item['repeat']} {item['mode']:3s} | "
            f"status={res['status']} pass={res['grade']['passed_checks']}/{res['grade']['total_checks']} "
            f"all={res['grade']['all_passed']} rev={res['revisions']} t={res['active_seconds']}s "
            f"inj={int(res['injected'])} adopt={int(res['observable_adoption']['adopted'])}",
            flush=True,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=("pilot", "source", "formal", "all"), required=True)
    parser.add_argument("--output", type=Path, default=ROOT / "runs/memory-ab-v2-20261216")
    parser.add_argument("--repeats", type=int, default=5)
    args = parser.parse_args()

    protocol = json.loads((ROOT / "benchmarks/memory_ab_v2/protocol.json").read_text(encoding="utf-8"))
    settings = _load_deepseek_settings()
    out_dir = args.output.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.phase in ("pilot", "all"):
        run_pilot(out_dir, settings, protocol)
    if args.phase in ("source", "all"):
        run_sources(out_dir, settings, protocol)
    if args.phase in ("formal", "all"):
        run_formal(out_dir, settings, protocol, repeats=args.repeats)


if __name__ == "__main__":
    main()
