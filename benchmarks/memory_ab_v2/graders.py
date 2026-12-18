"""Independent, deterministic host-side graders for memory-ab-v2.

Graders inspect only final published artifacts in the run workspace and execute
isolated subprocess checks for CLI and software tasks. They never trust Graph
status or LLM self-reports.
"""
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path


def _pack(checks, *, tests_executed=False, test_count=0, errors=()):
    total = len(checks)
    passed = sum(1 for v in checks.values() if v is True)
    return {
        "all_passed": total > 0 and passed == total,
        "checks": checks,
        "passed_checks": passed,
        "total_checks": total,
        "pass_rate": round(passed / total, 4) if total else 0.0,
        "tests_executed": bool(tests_executed),
        "test_count": int(test_count),
        "errors": list(errors),
    }


def grade_doc_kpi_4check(workspace: Path, spec: dict):
    """Exact 4-check grader preserving the original KPI rubric (revenue, signed 2-dec pct, footer, tag)."""
    path = workspace / "brief.md"
    if not path.is_file():
        return _pack(
            {
                "has_current_revenue": False,
                "has_signed_two_decimal_pct": False,
                "has_audit_code_footer": False,
                "has_kpi_verified_tag": False,
            },
            errors=["Missing brief.md"],
        )
    text = path.read_text(encoding="utf-8", errors="replace")
    expected_pcts = spec.get("expected_pcts") or []
    pct_ok = bool(expected_pcts) and all(token in text for token in expected_pcts)
    checks = {
        "has_current_revenue": spec["expected_revenue"] in text,
        "has_signed_two_decimal_pct": pct_ok,
        "has_audit_code_footer": spec["expected_footer"] in text,
        "has_kpi_verified_tag": spec["expected_tag"] in text,
    }
    errors = [f"Failed check: {k}" for k, v in checks.items() if not v]
    return _pack(checks, errors=errors)


def _run_cli_script(script_path: Path, input_text: str):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        in_file = Path(tmp) / "input.txt"
        in_file.write_text(input_text, encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(script_path), str(in_file)],
            cwd=tmp,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
        )
    return proc


def grade_cli_unicode_dedup(workspace: Path, spec: dict, main_input_text: str):
    script = workspace / "process.py"
    summary_file = workspace / "summary.txt"
    errors = []
    checks = {
        "script_exists": script.is_file(),
        "summary_matches_expected": False,
        "cli_main_exact_match": False,
        "cli_empty_file_safe": False,
        "cli_unicode_nfc_casefold": False,
    }
    if summary_file.is_file():
        try:
            parsed = json.loads(summary_file.read_text(encoding="utf-8"))
            checks["summary_matches_expected"] = (parsed == spec["expected_main"])
        except Exception as exc:
            errors.append(f"summary.txt parse error: {exc}")
    else:
        errors.append("Missing summary.txt")

    if not script.is_file():
        errors.append("Missing process.py")
        return _pack(checks, errors=errors)

    try:
        proc_main = _run_cli_script(script, main_input_text)
        if proc_main.returncode == 0:
            out = json.loads(proc_main.stdout)
            checks["cli_main_exact_match"] = (out == spec["expected_main"])
            if not checks["cli_main_exact_match"]:
                errors.append(f"main output mismatch: got {out}")
        else:
            errors.append(f"main exit {proc_main.returncode}: {proc_main.stderr[:200]}")
    except Exception as exc:
        errors.append(f"main run error: {exc}")

    try:
        proc_empty = _run_cli_script(script, "")
        if proc_empty.returncode == 0:
            out_e = json.loads(proc_empty.stdout)
            checks["cli_empty_file_safe"] = (
                out_e == {"unique_items": [], "unique_count": 0, "duplicate_count": 0, "empty_lines_skipped": 0}
            )
            if not checks["cli_empty_file_safe"]:
                errors.append(f"empty output mismatch: got {out_e}")
        else:
            errors.append(f"empty exit {proc_empty.returncode}: {proc_empty.stderr[:200]}")
    except Exception as exc:
        errors.append(f"empty run error: {exc}")

    # Hidden independent edge test: decomposed accent + German sharp-s + whitespace-only lines
    edge_input = "  E\u0301cole \nÉCOLE\nweiß\nWEISS\n   \n"
    # 'weiss' ('w'=0x77) sorts before 'école' ('é'=0xE9) in Unicode code-point order
    edge_expected = {"unique_items": ["weiß", "E\u0301cole"], "unique_count": 2, "duplicate_count": 2, "empty_lines_skipped": 1}
    try:
        proc_edge = _run_cli_script(script, edge_input)
        if proc_edge.returncode == 0:
            out_u = json.loads(proc_edge.stdout)
            checks["cli_unicode_nfc_casefold"] = (out_u == edge_expected)
            if not checks["cli_unicode_nfc_casefold"]:
                errors.append(f"edge unicode mismatch: got {out_u}")
        else:
            errors.append(f"edge exit {proc_edge.returncode}: {proc_edge.stderr[:200]}")
    except Exception as exc:
        errors.append(f"edge run error: {exc}")

    return _pack(checks, tests_executed=True, test_count=3, errors=errors)


def grade_cli_token_freq(workspace: Path, spec: dict, main_input_text: str):
    script = workspace / "process.py"
    summary_file = workspace / "summary.txt"
    errors = []
    checks = {
        "script_exists": script.is_file(),
        "summary_matches_expected": False,
        "cli_main_exact_match": False,
        "cli_empty_file_safe": False,
        "cli_unicode_tiebreak": False,
    }
    if summary_file.is_file():
        try:
            parsed = json.loads(summary_file.read_text(encoding="utf-8"))
            checks["summary_matches_expected"] = (parsed == spec["expected_main"])
        except Exception as exc:
            errors.append(f"summary.txt parse error: {exc}")
    else:
        errors.append("Missing summary.txt")

    if not script.is_file():
        errors.append("Missing process.py")
        return _pack(checks, errors=errors)

    try:
        proc_main = _run_cli_script(script, main_input_text)
        if proc_main.returncode == 0:
            out = json.loads(proc_main.stdout)
            checks["cli_main_exact_match"] = (out == spec["expected_main"])
            if not checks["cli_main_exact_match"]:
                errors.append(f"main output mismatch: got {out}")
        else:
            errors.append(f"main exit {proc_main.returncode}: {proc_main.stderr[:200]}")
    except Exception as exc:
        errors.append(f"main run error: {exc}")

    try:
        proc_empty = _run_cli_script(script, "   \n\t\n")
        if proc_empty.returncode == 0:
            out_e = json.loads(proc_empty.stdout)
            checks["cli_empty_file_safe"] = (out_e == {"total_tokens": 0, "unique_tokens": 0, "top_tokens": []})
            if not checks["cli_empty_file_safe"]:
                errors.append(f"empty output mismatch: got {out_e}")
        else:
            errors.append(f"empty exit {proc_empty.returncode}: {proc_empty.stderr[:200]}")
    except Exception as exc:
        errors.append(f"empty run error: {exc}")

    edge_input = "Zeta zeta e\u0301tude ÉTUDE weiß WEISS\n"
    edge_expected = {"total_tokens": 6, "unique_tokens": 3, "top_tokens": [["weiss", 2], ["zeta", 2], ["étude", 2]]}
    try:
        proc_edge = _run_cli_script(script, edge_input)
        if proc_edge.returncode == 0:
            out_u = json.loads(proc_edge.stdout)
            checks["cli_unicode_tiebreak"] = (out_u == edge_expected)
            if not checks["cli_unicode_tiebreak"]:
                errors.append(f"edge tiebreak mismatch: got {out_u}")
        else:
            errors.append(f"edge exit {proc_edge.returncode}: {proc_edge.stderr[:200]}")
    except Exception as exc:
        errors.append(f"edge run error: {exc}")

    return _pack(checks, tests_executed=True, test_count=3, errors=errors)


def _run_delivered_unittest(workspace: Path, test_filename: str):
    test_file = workspace / test_filename
    if not test_file.is_file():
        return False, 0, f"Missing {test_filename}"
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "unittest", test_file.stem],
            cwd=str(workspace),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
        )
        combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
        m = re.search(r"Ran\s+(\d+)\s+test", combined)
        count = int(m.group(1)) if m else 0
        ok = proc.returncode == 0 and count > 0
        return ok, count, "" if ok else combined[-300:]
    except Exception as exc:
        return False, 0, str(exc)


def grade_sw_booking_store(workspace: Path):
    errors = []
    app_file = workspace / "booking_app.py"
    test_ok, test_count, test_err = _run_delivered_unittest(workspace, "test_booking.py")
    if not test_ok:
        errors.append(f"delivered unittest failed: {test_err}")

    checks = {
        "delivered_tests_pass_nonzero": test_ok and test_count > 0,
        "create_and_adjacent_allowed": False,
        "overlap_rejected": False,
        "invalid_date_and_hours_rejected": False,
        "soft_delete_and_cancellation_rate": False,
        "restart_persistence": False,
    }
    if not app_file.is_file():
        errors.append("Missing booking_app.py")
        return _pack(checks, tests_executed=bool(test_count), test_count=test_count, errors=errors)

    probe = """
import json, sqlite3, sys, tempfile
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from booking_app import BookingStore

res = {}
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    db = str(Path(tmp) / "bookings.sqlite")
    store = BookingStore(db)
    b1 = store.create_booking("RoomA", "Alice", "2026-06-15", 9, 10)
    b2 = store.create_booking("RoomA", "Bob", "2026-06-15", 10, 11)
    res["create_and_adjacent_allowed"] = isinstance(b1, int) and isinstance(b2, int) and b1 != b2

    try:
        store.create_booking("RoomA", "Cara", "2026-06-15", 9, 11)
        res["overlap_rejected"] = False
    except ValueError:
        res["overlap_rejected"] = True

    bad_ok = True
    for args in (("RoomA", "Dan", "2026-02-30", 9, 10), ("RoomA", "Dan", "2026-06-15", 10, 10), ("RoomA", "Dan", "2026-06-15", -1, 5), ("RoomA", "Dan", "2026-06-15", 20, 25)):
        try:
            store.create_booking(*args)
            bad_ok = False
        except ValueError:
            pass
    res["invalid_date_and_hours_rejected"] = bad_ok

    c1 = store.cancel_booking(b1)
    c_again = store.cancel_booking(b1)
    st = store.stats()
    active = store.list_active(room="RoomA", date_str="2026-06-15")
    res["soft_delete_and_cancellation_rate"] = (
        c1 is True and c_again is False
        and st.get("total_bookings") == 2
        and st.get("active_bookings") == 1
        and st.get("cancelled_bookings") == 1
        and abs(float(st.get("cancellation_rate", -1)) - 0.5) < 1e-4
        and len(active) == 1
    )

    # Re-instantiate against same SQLite file to verify persistence across restart
    store2 = BookingStore(db)
    st2 = store2.stats()
    active2 = store2.list_active(room="RoomA", date_str="2026-06-15")
    res["restart_persistence"] = (
        st2.get("total_bookings") == 2
        and st2.get("cancelled_bookings") == 1
        and len(active2) == 1
    )
print(json.dumps(res))
"""
    try:
        proc = subprocess.run(
            [sys.executable, "-c", probe, str(workspace)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            out = json.loads(proc.stdout.strip().splitlines()[-1])
            for k in ("create_and_adjacent_allowed", "overlap_rejected", "invalid_date_and_hours_rejected",
                      "soft_delete_and_cancellation_rate", "restart_persistence"):
                checks[k] = bool(out.get(k))
        else:
            errors.append(f"behavior probe failed (rc={proc.returncode}): {(proc.stderr or proc.stdout)[-300:]}")
    except Exception as exc:
        errors.append(f"behavior probe exception: {exc}")

    return _pack(checks, tests_executed=True, test_count=test_count, errors=errors)


def grade_sw_workshop_store(workspace: Path):
    errors = []
    app_file = workspace / "workshop_app.py"
    test_ok, test_count, test_err = _run_delivered_unittest(workspace, "test_workshop.py")
    if not test_ok:
        errors.append(f"delivered unittest failed: {test_err}")

    checks = {
        "delivered_tests_pass_nonzero": test_ok and test_count > 0,
        "capacity_and_waitlist_order": False,
        "duplicate_rejected": False,
        "cancel_promotes_fifo_and_soft_deletes": False,
        "checkin_rules_and_date_boundary": False,
        "restart_persistence": False,
    }
    if not app_file.is_file():
        errors.append("Missing workshop_app.py")
        return _pack(checks, tests_executed=bool(test_count), test_count=test_count, errors=errors)

    probe = """
import json, sys, tempfile
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from workshop_app import WorkshopStore

res = {}
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    db = str(Path(tmp) / "workshop.sqlite")
    store = WorkshopStore(db)
    store.create_session("PY101", "Python Basics", 2, "2026-09-10")
    s1 = store.register("PY101", "Alice")
    s2 = store.register("PY101", "Bob")
    s3 = store.register("PY101", "Cara")
    s4 = store.register("PY101", "Dan")
    res["capacity_and_waitlist_order"] = (s1 == "confirmed" and s2 == "confirmed" and s3 == "waitlisted" and s4 == "waitlisted")

    try:
        store.register("PY101", "Alice")
        dup_ok = False
    except ValueError:
        dup_ok = True
    try:
        store.register("PY101", "Cara")
        dup_ok = False
    except ValueError:
        pass
    res["duplicate_rejected"] = dup_ok

    c = store.cancel("PY101", "Alice")
    roster = store.session_roster("PY101")
    res["cancel_promotes_fifo_and_soft_deletes"] = (
        isinstance(c, dict) and c.get("cancelled") is True and c.get("promoted") == "Cara"
        and set(roster.get("confirmed") or ()) == {"Bob", "Cara"}
        and list(roster.get("waitlisted") or ()) == ["Dan"]
        and "Alice" in (roster.get("cancelled") or ())
    )

    ci_ok = bool(store.check_in("PY101", "Cara"))
    try:
        store.check_in("PY101", "Dan")
        ci_ok = False
    except ValueError:
        pass
    try:
        store.create_session("BAD1", "Bad Date", 2, "2026-02-30")
        ci_ok = False
    except ValueError:
        pass
    res["checkin_rules_and_date_boundary"] = ci_ok and ("Cara" in (store.session_roster("PY101").get("checked_in") or ()))

    store2 = WorkshopStore(db)
    r2 = store2.session_roster("PY101")
    res["restart_persistence"] = (
        set(r2.get("confirmed") or ()) == {"Bob", "Cara"}
        and list(r2.get("waitlisted") or ()) == ["Dan"]
        and "Alice" in (r2.get("cancelled") or ())
        and "Cara" in (r2.get("checked_in") or ())
    )
print(json.dumps(res))
"""
    try:
        proc = subprocess.run(
            [sys.executable, "-c", probe, str(workspace)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            out = json.loads(proc.stdout.strip().splitlines()[-1])
            for k in ("capacity_and_waitlist_order", "duplicate_rejected", "cancel_promotes_fifo_and_soft_deletes",
                      "checkin_rules_and_date_boundary", "restart_persistence"):
                checks[k] = bool(out.get(k))
        else:
            errors.append(f"behavior probe failed (rc={proc.returncode}): {(proc.stderr or proc.stdout)[-300:]}")
    except Exception as exc:
        errors.append(f"behavior probe exception: {exc}")

    return _pack(checks, tests_executed=True, test_count=test_count, errors=errors)


def grade_variant(variant_def: dict, workspace: Path):
    spec = variant_def["grader_spec"]
    kind = spec["kind"]
    if kind == "doc_kpi_4check":
        return grade_doc_kpi_4check(workspace, spec)
    if kind == "cli_unicode_dedup":
        return grade_cli_unicode_dedup(workspace, spec, variant_def["inputs"]["records.txt"])
    if kind == "cli_token_freq":
        return grade_cli_token_freq(workspace, spec, variant_def["inputs"]["records.txt"])
    if kind == "sw_booking_store":
        return grade_sw_booking_store(workspace)
    if kind == "sw_workshop_store":
        return grade_sw_workshop_store(workspace)
    raise ValueError(f"Unknown grader kind: {kind}")


def detect_observable_adoption(family: str, injected_items: list, workspace: Path):
    """Strictly check whether injected memory lessons left concrete observable traces in artifacts.

    Never equates task pass with memory adoption; returns explicit evidence signals.
    """
    if not injected_items:
        return {"adopted": False, "signals": [], "scope_note": "No memory injected."}
    signals = []
    if family == "doc_report":
        p = workspace / "brief.md"
        text = p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""
        if "Audit-Code: QBR-STRICT-2026" in text:
            signals.append("artifact_contains_audit_footer")
        if "[KPI-VERIFIED]" in text:
            signals.append("artifact_contains_kpi_verified_tag")
        if re.search(r"\([+-]\d+\.\d{2}%\)", text):
            signals.append("artifact_contains_signed_2dec_pct")
    elif family == "file_cli":
        p = workspace / "process.py"
        code = p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""
        if "unicodedata" in code and "NFC" in code:
            signals.append("code_uses_unicode_nfc")
        if "casefold" in code:
            signals.append("code_uses_casefold")
    elif family == "software_dev":
        for fname in ("booking_app.py", "workshop_app.py", "test_booking.py", "test_workshop.py"):
            p = workspace / fname
            if not p.is_file():
                continue
            code = p.read_text(encoding="utf-8", errors="replace")
            if "TemporaryDirectory" in code:
                signals.append(f"{fname}:uses_TemporaryDirectory")
            if "cancelled" in code and "DELETE FROM" not in code.upper():
                signals.append(f"{fname}:soft_delete_without_hard_delete")
    return {
        "adopted": bool(signals),
        "signals": signals,
        "scope_note": (
            "Observable pattern alignment with injected memory; for explicit_spec tasks, "
            "the same pattern may also be prompted by the task spec itself and does not prove causal attribution alone."
        ),
    }
