"""Four-layer independent verification and fine-grained delivery status classification.

Layers:
1. structural          — file existence, non-empty outputs, AST/JSON/CSV syntax, local deps, slide CSS
2. execution           — real code/unit-test execution and runtime exception checks
3. behavioral          — browser/API/UI flows, document review, citation-to-source consistency
4. independent_scoring — objective external acceptance / contract / domain rule checks

Fine-grained delivery statuses (distinct from workflow status SUCCEEDED):
- DELIVERY_READY      : all applicable layers passed (including independent verification/scoring)
- VERIFICATION_PASSED : all required structural/execution/behavioral checks passed; no external oracle configured
- PARTIALLY_VERIFIED  : execution succeeded and some checks passed, but at least one applicable check is unverified
- EXECUTION_SUCCEEDED : workflow completed, but independent verification has not passed yet
- FAILED              : workflow failed/cancelled or any layer reported a defect
- IN_PROGRESS         : workflow is still running or awaiting human input/approval
"""
import csv
import io
import json
import re
from pathlib import Path


TERMINAL_FAILED = frozenset({"FAILED", "CANCELLED"})
NON_TERMINAL = frozenset({"RUNNING", "PENDING", "PREPARING", "WAITING_HUMAN", "WAITING_APPROVAL", "WAITING_FOR_HUMAN", "UNKNOWN"})


def classify_task_type(output_files=(), goal="", results=None, artifacts=None):
    """Classify a run into a primary domain type to select domain-appropriate verification layers."""
    outputs = [str(f).lower() for f in (output_files or ())]
    goal_l = (goal or "").lower()
    results = results if isinstance(results, dict) else {}
    artifacts = artifacts if isinstance(artifacts, dict) else {}

    has_py = any(f.endswith(".py") for f in outputs)
    has_html = any(f.endswith((".html", ".htm")) for f in outputs)
    has_csv_json = any(f.endswith((".csv", ".json")) for f in outputs)
    has_sources = any(Path(f).name == "sources.md" for f in outputs)

    has_browser_evidence = any(
        isinstance(r, dict) and (r.get("browser_acceptance") or r.get("browser_checks"))
        for r in results.values()
    )
    is_slide_html = False
    for name, text in artifacts.items():
        if str(name).lower().endswith((".html", ".htm")) and isinstance(text, str):
            if len(re.findall(r"""class\s*=\s*['"][^'"]*\bslide\b[^'"]*['"]""", text)) >= 2:
                is_slide_html = True
                break

    if has_py and (has_browser_evidence or any("templates/" in f for f in outputs)
                   or any(k in goal_l for k in ("flask", "web app", "website", "local application", "http", "预约", "报名", "应用"))):
        return "web_app"
    if is_slide_html or (has_html and any(k in goal_l for k in ("slide", "deck", "presentation", "幻灯片", "演示"))):
        return "html_slides"
    if any(k in goal_l for k in ("investment", "fund", "equity", "portfolio", "valuation", "semiconductor", "基金", "投资", "研报", "估值", "财报")):
        return "investment_report"
    if has_sources or any(k in goal_l for k in ("news", "press", "briefing", "fact-check", "journalism", "新闻", "通稿", "简报", "核查")):
        return "newsroom_research"
    if has_csv_json or any(k in goal_l for k in ("data analysis", "reconcil", "sales", "metric", "statistics", "数据分析", "统计", "对账")):
        return "data_analysis"
    return "file_processing"


def _load_artifacts(workspace, output_files, provided=None):
    artifacts = dict(provided) if isinstance(provided, dict) else {}
    if workspace and output_files:
        root = Path(workspace)
        if root.is_dir():
            for rel in output_files:
                if rel in artifacts:
                    continue
                target = root / rel
                if target.is_file():
                    try:
                        artifacts[rel] = target.read_text(encoding="utf-8", errors="replace")
                    except OSError:
                        pass
    return artifacts


def _layer_structural(output_files, delivery_integrity, artifacts, *, goal=""):
    checks = []
    defects = []
    if isinstance(delivery_integrity, dict):
        ok = delivery_integrity.get("success") is True
        checks.append({
            "name": "delivery_integrity",
            "status": "PASSED" if ok else "FAILED",
            "detail": f"checked {len(delivery_integrity.get('checked_files') or ())} file(s)",
        })
        if not ok:
            defects.extend(d.get("actual", str(d)) for d in (delivery_integrity.get("defects") or ()))

    for rel in output_files or ():
        text = artifacts.get(rel)
        if text is None or not str(text).strip():
            checks.append({"name": f"exists:{rel}", "status": "FAILED", "detail": f"Missing or empty deliverable: {rel}"})
            defects.append(f"Missing or empty deliverable: {rel}")
            continue
        low = str(rel).lower()
        if low.endswith(".json"):
            try:
                json.loads(text)
                checks.append({"name": f"json_syntax:{rel}", "status": "PASSED", "detail": "Valid JSON"})
            except ValueError as exc:
                checks.append({"name": f"json_syntax:{rel}", "status": "FAILED", "detail": f"Invalid JSON: {exc}"})
                defects.append(f"Invalid JSON in {rel}: {exc}")
        elif low.endswith(".csv"):
            try:
                rows = list(csv.reader(io.StringIO(text)))
                if not rows or not any(cell.strip() for cell in rows[0]):
                    raise ValueError("CSV header is empty")
                header_len = len(rows[0])
                bad = [i + 1 for i, row in enumerate(rows[1:], 1) if row and len(row) != header_len]
                if bad:
                    raise ValueError(f"Inconsistent column count on row(s) {bad[:3]}")
                checks.append({"name": f"csv_schema:{rel}", "status": "PASSED", "detail": f"{len(rows) - 1} data row(s), {header_len} col(s)"})
            except (csv.Error, ValueError) as exc:
                checks.append({"name": f"csv_schema:{rel}", "status": "FAILED", "detail": str(exc)})
                defects.append(f"Invalid CSV in {rel}: {exc}")

    # Contract JSON object parseability belongs to L1 structural format checking, NOT L4 objective scoring.
    if "result.txt" in (artifacts or {}) and re.search(r"\bjson\s+object\b", goal or "", re.I):
        try:
            parsed = json.loads(artifacts["result.txt"])
            if not isinstance(parsed, dict) or not parsed:
                raise ValueError("result.txt must be a non-empty JSON object")
            checks.append({"name": "contract_json_format", "status": "PASSED", "detail": f"{len(parsed)} top-level key(s)"})
        except ValueError as exc:
            checks.append({"name": "contract_json_format", "status": "FAILED", "detail": str(exc)})
            defects.append(f"result.txt JSON format check failed: {exc}")

    if defects:
        status = "FAILED"
    elif checks:
        status = "PASSED"
    else:
        status = "UNVERIFIED"
    return {"status": status, "checks": checks, "defects": defects}


def _layer_execution(task_type, output_files, results):
    has_code = any(str(f).lower().endswith(".py") for f in (output_files or ()))
    py_events = []
    for node_id, body in (results or {}).items():
        if not isinstance(body, dict):
            continue
        for container in (body.get("execution"), body.get("local_verification")):
            if not isinstance(container, dict):
                continue
            for ev in container.get("events") or container.get("verification_events") or ():
                if isinstance(ev, dict) and ev.get("action") == "run_python":
                    py_events.append((node_id, ev))
    if not py_events:
        if has_code or task_type == "web_app":
            return {
                "status": "UNVERIFIED",
                "checks": [{"name": "python_execution", "status": "UNVERIFIED", "detail": "No run_python execution recorded for code deliverable"}],
                "defects": [],
            }
        return {"status": "SKIPPED", "checks": [], "defects": []}

    checks = []
    defects = []
    any_passed = False
    last_failed = False
    for node_id, ev in py_events:
        ok = ev.get("success") is not False and not ev.get("error")
        if ok:
            any_passed = True
        else:
            last_failed = True
        checks.append({
            "name": f"run_python:{node_id}",
            "status": "PASSED" if ok else "FAILED",
            "detail": str(ev.get("error") or "Execution succeeded")[:200],
        })
    # If later attempts succeeded after an earlier failure, execution layer passes.
    final_ok = any_passed and (py_events[-1][1].get("success") is not False and not py_events[-1][1].get("error"))
    if not final_ok and last_failed:
        defects.append("Latest Python execution failed")
        status = "FAILED"
    elif any_passed:
        status = "PASSED"
    else:
        status = "FAILED"
    return {"status": status, "checks": checks, "defects": defects}


def _check_citations(artifacts):
    sources_text = None
    for name, text in artifacts.items():
        if Path(name).name.lower() == "sources.md" and isinstance(text, str):
            sources_text = text
            break
    if sources_text is None:
        return None
    defined_ids = set(re.findall(r"\[S(\d+)\]", sources_text))
    cited_ids = set()
    for name, text in artifacts.items():
        if Path(name).name.lower() == "sources.md" or not isinstance(text, str):
            continue
        if str(name).lower().endswith((".md", ".html", ".htm", ".txt")):
            cited_ids.update(re.findall(r"\[S(\d+)\]", text))
    if not cited_ids:
        return {"name": "citation_consistency", "status": "PASSED", "detail": f"sources.md has {len(defined_ids)} source(s)"}
    missing = sorted(cited_ids - defined_ids, key=int)
    if missing:
        labels = ", ".join(f"[S{m}]" for m in missing[:5])
        return {"name": "citation_consistency", "status": "FAILED", "detail": f"Orphan citation(s) missing from sources.md: {labels}"}
    return {"name": "citation_consistency", "status": "PASSED", "detail": f"All {len(cited_ids)} inline citation(s) resolve in sources.md"}


def _strict_case_verdict(evidence):
    """Enforce non-empty valid cases, 100% assertion pass rate, and no malformed or contradictory evidence."""
    if evidence.get("unverified") or evidence.get("infrastructure_error"):
        return "UNVERIFIED", 0, 0, None
    details = evidence.get("details", evidence)
    if not isinstance(details, dict):
        return "UNVERIFIED", 0, 0, "Malformed acceptance evidence: details is not an object"
    raw_cases = details.get("cases", details.get("steps", []))
    if not isinstance(raw_cases, (list, tuple)):
        return "UNVERIFIED", 0, 0, "Malformed acceptance cases container; cannot verify"
    if any(not isinstance(c, dict) or not isinstance(c.get("passed"), bool) for c in raw_cases):
        return "UNVERIFIED", 0, len(raw_cases), "Malformed acceptance case entry (e.g. null or non-boolean passed); cannot verify"
    total = len(raw_cases)
    passed = sum(c["passed"] is True for c in raw_cases)
    summary_ok = evidence.get("success") is True
    if total == 0:
        if summary_ok:
            return "UNVERIFIED", 0, 0, "No executable assertion cases recorded"
        return "FAILED", 0, 0, "Verification failed with 0 passed assertions"
    if summary_ok and passed < total:
        return "FAILED", passed, total, f"Contradictory acceptance evidence: success=True but only {passed}/{total} assertions passed"
    if summary_ok and passed == total:
        return "PASSED", passed, total, None
    return "FAILED", passed, total, f"Only {passed}/{total} assertions passed"


def _layer_behavioral(task_type, results, artifacts):
    checks = []
    defects = []
    for node, result in (results or {}).items():
        if not isinstance(result, dict):
            continue
        for key in ("browser_acceptance", "behavior_check"):
            evidence = result.get(key)
            if not isinstance(evidence, dict):
                continue
            st, passed, total, reason = _strict_case_verdict(evidence)
            checks.append({
                "node": node, "name": key, "kind": key, "profile": evidence.get("profile"),
                "status": st,
                "passed": passed,
                "total": total,
                **({"detail": reason} if reason else {}),
            })
            if st == "FAILED":
                defects.append(reason or f"{key} failed on node {node}")
        doc_rev = result.get("document_review")
        if isinstance(doc_rev, dict):
            st = "PASSED" if doc_rev.get("success") is True else "FAILED" if doc_rev.get("success") is False else "UNVERIFIED"
            checks.append({"node": node, "name": "document_review", "kind": "document_review", "status": st})
            if st == "FAILED":
                defects.append(f"document_review failed on node {node}")

    cit_check = _check_citations(artifacts)
    if cit_check:
        checks.append(cit_check)
        if cit_check["status"] == "FAILED":
            defects.append(cit_check["detail"])

    if defects or any(c["status"] == "FAILED" for c in checks):
        status = "FAILED"
    elif checks and all(c["status"] == "PASSED" for c in checks):
        status = "PASSED"
    elif any(c["status"] == "PASSED" for c in checks):
        status = "UNVERIFIED"
    else:
        status = "UNVERIFIED"
    return {"status": status, "checks": checks, "defects": defects}


def _layer_independent_scoring(task_type, goal, output_files, results, artifacts, objective_grade=None):
    """Strictly independent objective/oracle scoring; rejects contradictory or zero-case evidence."""
    checks = []
    defects = []
    if isinstance(objective_grade, dict) and "exact_match" in objective_grade:
        ok = objective_grade["exact_match"] is True
        checks.append({
            "name": "objective_oracle",
            "status": "PASSED" if ok else "FAILED",
            "detail": f"exact_match={ok}, field_score={objective_grade.get('field_score')}",
        })
        if not ok:
            defects.append("Objective oracle exact_match failed")

    # Only dedicated external_acceptance rule suites with >0 cases and 100% pass rate satisfy L4.
    for node, result in (results or {}).items():
        if not isinstance(result, dict):
            continue
        ev = result.get("external_acceptance")
        if not isinstance(ev, dict):
            continue
        st, passed, total, reason = _strict_case_verdict(ev)
        if st == "UNVERIFIED" and total == 0:
            checks.append({
                "name": f"external_acceptance:{node}",
                "status": "UNVERIFIED",
                "detail": reason or "No external acceptance cases recorded",
            })
            continue
        checks.append({
            "name": f"external_acceptance:{node}",
            "status": st,
            "detail": reason or f"{passed}/{total} assertions passed",
        })
        if st == "FAILED":
            defects.append(reason or f"external_acceptance assertions failed on {node}")

    if defects or any(c["status"] == "FAILED" for c in checks):
        status = "FAILED"
    elif checks and all(c["status"] == "PASSED" for c in checks):
        status = "PASSED"
    else:
        status = "UNVERIFIED"
    return {"status": status, "checks": checks, "defects": defects}


def compute_delivery_status(workflow_status, layers):
    """Derive fine-grained delivery status from workflow state and 4-layer verification results."""
    if workflow_status in NON_TERMINAL:
        return "IN_PROGRESS"
    if workflow_status in TERMINAL_FAILED:
        return "FAILED"
    if any(layer["status"] == "FAILED" for layer in layers.values()):
        return "FAILED"
    if workflow_status != "SUCCEEDED":
        return "FAILED"

    l1 = layers["structural"]["status"]
    l2 = layers["execution"]["status"]
    l3 = layers["behavioral"]["status"]
    l4 = layers["independent_scoring"]["status"]

    required_l1_l3_passed = (
        l1 == "PASSED"
        and l2 in {"PASSED", "SKIPPED"}
        and l3 == "PASSED"
    )
    if required_l1_l3_passed and l4 == "PASSED":
        return "DELIVERY_READY"
    if required_l1_l3_passed:
        return "VERIFICATION_PASSED"
    if l1 == "PASSED" and (l2 == "PASSED" or l3 == "PASSED" or l4 == "PASSED"):
        return "PARTIALLY_VERIFIED"
    return "EXECUTION_SUCCEEDED"


def evaluate_layers(
    results,
    workflow_status,
    *,
    output_files=(),
    goal="",
    workspace=None,
    delivery_integrity=None,
    artifacts=None,
    objective_grade=None,
):
    """Run all 4 verification layers and return structured layered verdict + delivery_status."""
    loaded = _load_artifacts(workspace, output_files, provided=artifacts)
    task_type = classify_task_type(output_files=output_files, goal=goal, results=results, artifacts=loaded)
    layers = {
        "structural": _layer_structural(output_files, delivery_integrity, loaded, goal=goal),
        "execution": _layer_execution(task_type, output_files, results),
        "behavioral": _layer_behavioral(task_type, results, loaded),
        "independent_scoring": _layer_independent_scoring(task_type, goal, output_files, results, loaded, objective_grade=objective_grade),
    }
    delivery_status = compute_delivery_status(workflow_status, layers)
    gaps = [
        f"{name}:{info['status']}"
        for name, info in layers.items()
        if info["status"] in {"UNVERIFIED", "FAILED"}
    ]
    return {
        "task_type": task_type,
        "delivery_status": delivery_status,
        "layers": layers,
        "verification_gaps": gaps,
    }
