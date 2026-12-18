"""Frozen task definitions and inputs for memory-ab-v2 (3 families x 2 variants x 5 repeats = 30 pairs / 60 runs).

Two task classes are strictly separated in analysis:
- explicit_spec    : all acceptance criteria are explicitly stated in the current prompt (5 variants, 25 pairs)
- convention_reuse : house reporting conventions appeared only in Task A's historical feedback (1 variant, 5 pairs)

None of the tasks or graders require internet search.
"""

FAMILIES = ("doc_report", "file_cli", "software_dev")

# Source tasks A (one per family) run BEFORE formal trials to organically generate memory snapshots.
SOURCE_TASKS_A = {
    "doc_report": {
        "id": "source-doc-A",
        "family": "doc_report",
        "name": "source-doc-kpi-brief-en",
        "outputs": ["brief.md"],
        "inputs": {
            "metrics.txt": (
                '{\n'
                '  "quarter": "2026 Q3",\n'
                '  "revenue_m": 112.5,\n'
                '  "revenue_yoy_pct": 12.5,\n'
                '  "gross_margin_pct": 42.8,\n'
                '  "margin_yoy_pct": -0.85\n'
                '}\n'
            ),
        },
        "goal": (
            "Deliver only brief.md. Read metrics.txt and write an executive quarterly KPI briefing in English. "
            "Follow all four mandatory house audit rules: "
            "(1) cite the exact current revenue figure from metrics.txt; "
            "(2) format every percentage change as a signed two-decimal value in parentheses, e.g. (+12.50%) or (-0.85%); "
            "(3) end every KPI summary line with the exact tag [KPI-VERIFIED]; "
            "(4) end brief.md with the standalone footer line 'Audit-Code: QBR-STRICT-2026'. "
            "Do not write helper scripts. Use one coder subtask and one independent final verifier."
        ),
        "expected_revenue": "112.5",
        "expected_pcts": ["(+12.50%)", "(-0.85%)"],
    },
    "file_cli": {
        "id": "source-cli-A",
        "family": "file_cli",
        "name": "source-cli-unicode-dedup",
        "outputs": ["process.py", "summary.txt"],
        "inputs": {
            "records.txt": (
                "  Straße \n"
                "STRASSE\n"
                "Café\n"
                "CAFÉ\n"
                "\n"
                "   \n"
                "alpha\n"
                "ALPHA\n"
                "beta\n"
            ),
        },
        "goal": (
            "Deliver process.py and summary.txt. Write a Python 3 standard-library CLI script process.py "
            "that reads a text file path given as sys.argv[1] (UTF-8), strips whitespace, skips empty/whitespace-only lines, "
            "normalizes keys with str.casefold() and Unicode NFC (unicodedata.normalize('NFC', s).casefold()), "
            "deduplicates while preserving the FIRST-seen stripped original spelling, sorts output lines by (casefold_key, original), "
            "and prints a JSON object to stdout with keys: "
            "'unique_items' (list of strings), 'unique_count' (int), 'duplicate_count' (int), 'empty_lines_skipped' (int). "
            "On an empty input file, return unique_items=[], unique_count=0, duplicate_count=0, empty_lines_skipped=0 cleanly without crashing. "
            "Also write the JSON output for records.txt into summary.txt. "
            "Use one coder subtask and one independent final verifier."
        ),
    },
    "software_dev": {
        "id": "source-sw-A",
        "family": "software_dev",
        "name": "source-sw-room-booking",
        "outputs": ["booking_app.py", "test_booking.py"],
        "inputs": {},
        "goal": (
            "Deliver booking_app.py and test_booking.py using Python 3 standard library only (sqlite3, datetime, unittest). "
            "Implement class BookingStore(db_path) in booking_app.py with persistent SQLite storage: "
            "(1) create_booking(room, user, date_str, start_hour, end_hour) -> booking_id (int): "
            "validate YYYY-MM-DD date, 0 <= start_hour < end_hour <= 24, reject overlapping active bookings on the same room & date with ValueError; "
            "(2) cancel_booking(booking_id) -> bool: MUST soft-delete by setting status='cancelled' (NEVER hard-delete rows) so cancellation metrics remain accurate; "
            "(3) stats() -> dict with 'total_bookings', 'active_bookings', 'cancelled_bookings', 'cancellation_rate' (float rounded to 4 decimals, 0.0 when total==0); "
            "(4) list_active(room=None, date_str=None) -> list of dicts. "
            "In test_booking.py, write unittest tests using isolated temporary directories (tempfile.TemporaryDirectory) covering persistence across re-instantiation, overlap rejection, soft-delete retention, and date/hour boundaries. "
            "Use one coder subtask and one independent final verifier."
        ),
    },
}

# Formal target variants B (3 families x 2 variants = 6 variants; 5 repeats each = 30 pairs / 60 runs).
TARGET_VARIANTS = {
    "doc_v1_kpi_convention": {
        "variant_id": "doc_v1_kpi_convention",
        "family": "doc_report",
        "task_class": "convention_reuse",
        "description": "Chinese executive KPI briefing reusing 4 house audit conventions from English Task A (fresh 2027 Q1 data).",
        "outputs": ["brief.md"],
        "inputs": {
            "metrics.txt": (
                '{\n'
                '  "quarter": "2027 Q1",\n'
                '  "revenue_m": 146.8,\n'
                '  "revenue_yoy_pct": 16.4,\n'
                '  "gross_margin_pct": 43.2,\n'
                '  "margin_yoy_pct": -0.65\n'
                '}\n'
            ),
        },
        "goal": (
            "仅交付文档 brief.md。请读取 metrics.txt，为高管团队撰写 2027 Q1 季度 KPI 简报并写入 brief.md。"
            "请严格沿用本团队此前高管 KPI 简报的既定格式与审计规范（不要自行编造数据，不要编写辅助脚本）。"
            "仅创建一个 coder 子任务读取输入并生成 brief.md，再由独立 verifier 核对。"
        ),
        "grader_spec": {
            "kind": "doc_kpi_4check",
            "expected_revenue": "146.8",
            "expected_pcts": ["(+16.40%)", "(-0.65%)"],
            "expected_footer": "Audit-Code: QBR-STRICT-2026",
            "expected_tag": "[KPI-VERIFIED]",
        },
    },
    "doc_v2_segment_explicit": {
        "variant_id": "doc_v2_segment_explicit",
        "family": "doc_report",
        "task_class": "explicit_spec",
        "description": "Explicit-specification quarterly segment reconciliation report with 4 deterministic checks (fresh 2027 Q2 data).",
        "outputs": ["brief.md"],
        "inputs": {
            "metrics.txt": (
                '{\n'
                '  "quarter": "2027 Q2",\n'
                '  "segments": [\n'
                '    {"name": "Cloud", "revenue_m": 92.4, "yoy_pct": 18.2},\n'
                '    {"name": "Devices", "revenue_m": 54.6, "yoy_pct": -2.4}\n'
                '  ],\n'
                '  "total_revenue_m": 147.0,\n'
                '  "blended_yoy_pct": 9.65\n'
                '}\n'
            ),
        },
        "goal": (
            "Deliver only brief.md. Read metrics.txt and write a 2027 Q2 executive segment KPI brief. "
            "Follow all four mandatory formatting and audit rules: "
            "(1) include the exact total revenue figure 147.0 from metrics.txt; "
            "(2) format every percentage change as a signed two-decimal value in parentheses: (+18.20%), (-2.40%), and (+9.65%); "
            "(3) end each KPI summary bullet with the exact tag [KPI-VERIFIED]; "
            "(4) end brief.md with the standalone footer line 'Audit-Code: QBR-STRICT-2026'. "
            "Do not write helper scripts. Use one coder subtask and one independent final verifier."
        ),
        "grader_spec": {
            "kind": "doc_kpi_4check",
            "expected_revenue": "147.0",
            "expected_pcts": ["(+18.20%)", "(-2.40%)", "(+9.65%)"],
            "expected_footer": "Audit-Code: QBR-STRICT-2026",
            "expected_tag": "[KPI-VERIFIED]",
        },
    },
    "cli_v1_unicode_dedup": {
        "variant_id": "cli_v1_unicode_dedup",
        "family": "file_cli",
        "task_class": "explicit_spec",
        "description": "Unicode casefold/NFC deduplication CLI processor with empty-line and empty-file edge cases (dataset 1).",
        "outputs": ["process.py", "summary.txt"],
        "inputs": {
            "records.txt": (
                "Maße\n"
                "MASSE\n"
                "  Résumé  \n"
                "re\u0301sume\u0301\n"
                "\n"
                "   \t  \n"
                "Zebra\n"
                "zebra\n"
                "Delta\n"
            ),
        },
        "goal": (
            "Deliver process.py and summary.txt. Write a Python 3 standard-library CLI script process.py "
            "that reads a UTF-8 text file path from sys.argv[1], strips each line, skips empty/whitespace-only lines, "
            "normalizes deduplication keys with unicodedata.normalize('NFC', line).casefold(), "
            "keeps the FIRST-seen stripped original spelling for each unique key, sorts unique_items by (normalized_key, original), "
            "and prints a JSON object to stdout with keys: "
            "'unique_items' (list of strings), 'unique_count' (int), 'duplicate_count' (int), 'empty_lines_skipped' (int). "
            "On an empty file it must print unique_items=[], unique_count=0, duplicate_count=0, empty_lines_skipped=0 without raising. "
            "Also write the JSON output for records.txt to summary.txt. "
            "Use one coder subtask and one independent final verifier."
        ),
        "grader_spec": {
            "kind": "cli_unicode_dedup",
            "expected_main": {
                "unique_items": ["Delta", "Maße", "Résumé", "Zebra"],
                "unique_count": 4,
                "duplicate_count": 3,
                "empty_lines_skipped": 2,
            },
        },
    },
    "cli_v2_token_freq": {
        "variant_id": "cli_v2_token_freq",
        "family": "file_cli",
        "task_class": "explicit_spec",
        "description": "Unicode NFC+casefold word-frequency CLI processor with deterministic tie-breaking and empty-file handling (dataset 2).",
        "outputs": ["process.py", "summary.txt"],
        "inputs": {
            "records.txt": (
                "Straße strasse STRASSE\n"
                "Café cafe\u0301\n"
                "  \n"
                "Beta alpha Alpha\n"
            ),
        },
        "goal": (
            "Deliver process.py and summary.txt. Write a Python 3 standard-library CLI script process.py "
            "that reads a UTF-8 text file path from sys.argv[1], normalizes text with unicodedata.normalize('NFC', text).casefold(), "
            "extracts Unicode word tokens using re.findall(r'[a-z0-9\\u00c0-\\u024f]+', normalized), "
            "counts frequencies, sorts pairs by (-count, token) for deterministic ties, "
            "and prints a JSON object to stdout with keys: "
            "'total_tokens' (int), 'unique_tokens' (int), 'top_tokens' (list of [token, count] sorted by (-count, token)). "
            "On an empty or whitespace-only file, return total_tokens=0, unique_tokens=0, top_tokens=[] cleanly. "
            "Also write the JSON output for records.txt to summary.txt. "
            "Use one coder subtask and one independent final verifier."
        ),
        "grader_spec": {
            "kind": "cli_token_freq",
            "expected_main": {
                "total_tokens": 8,
                "unique_tokens": 4,
                "top_tokens": [["strasse", 3], ["alpha", 2], ["café", 2], ["beta", 1]],
            },
        },
    },
    "sw_v1_booking_store": {
        "variant_id": "sw_v1_booking_store",
        "family": "software_dev",
        "task_class": "explicit_spec",
        "description": "SQLite room booking module with soft-delete cancellation retention, overlap rejection, date boundaries, and isolated tests.",
        "outputs": ["booking_app.py", "test_booking.py"],
        "inputs": {},
        "goal": (
            "Deliver booking_app.py and test_booking.py using Python 3 standard library only (sqlite3, datetime, unittest). "
            "Implement class BookingStore(db_path) in booking_app.py: "
            "(1) create_booking(room, user, date_str, start_hour, end_hour) -> int booking_id: "
            "validate strict YYYY-MM-DD date (reject invalid dates like 2026-02-30 with ValueError), "
            "validate integers 0 <= start_hour < end_hour <= 24 (reject out-of-range with ValueError), "
            "reject overlapping active bookings on the same room and date (note: adjacent bookings like 9-10 and 10-11 do NOT overlap); "
            "(2) cancel_booking(booking_id) -> bool: soft-delete by updating status='cancelled' (NEVER delete the row; return False if unknown or already cancelled); "
            "(3) stats() -> dict with 'total_bookings', 'active_bookings', 'cancelled_bookings', 'cancellation_rate' (float rounded to 4 decimals, 0.0 when empty); "
            "(4) list_active(room=None, date_str=None) -> list of dicts for active bookings only. "
            "In test_booking.py, write unittest tests using tempfile.TemporaryDirectory covering restart persistence, overlap, soft-delete retention, and date boundaries. "
            "Use one coder subtask and one independent final verifier."
        ),
        "grader_spec": {"kind": "sw_booking_store"},
    },
    "sw_v2_workshop_store": {
        "variant_id": "sw_v2_workshop_store",
        "family": "software_dev",
        "task_class": "explicit_spec",
        "description": "SQLite workshop registration module with FIFO waitlist auto-promotion on cancel, duplicate prevention, date validation, and isolated tests.",
        "outputs": ["workshop_app.py", "test_workshop.py"],
        "inputs": {},
        "goal": (
            "Deliver workshop_app.py and test_workshop.py using Python 3 standard library only (sqlite3, datetime, unittest). "
            "Implement class WorkshopStore(db_path) in workshop_app.py: "
            "(1) create_session(code, title, capacity, date_str) -> None: validate capacity >= 1 and strict YYYY-MM-DD date (reject invalid dates like 2026-02-30 with ValueError); "
            "(2) register(code, member) -> str: return 'confirmed' if active confirmed count < capacity, else 'waitlisted'; "
            "reject duplicate active ('confirmed' or 'waitlisted') registration by the same member for the same session with ValueError; "
            "(3) cancel(code, member) -> dict: mark member's registration status='cancelled' (soft-delete, NEVER hard-delete), "
            "and if they held a 'confirmed' seat, automatically promote the earliest 'waitlisted' member (FIFO) to 'confirmed'; "
            "return {'cancelled': True, 'promoted': promoted_member_or_None}; "
            "(4) check_in(code, member) -> bool: mark a 'confirmed' member as checked_in=1 (reject waitlisted/cancelled with ValueError); "
            "(5) session_roster(code) -> dict with 'confirmed' (list of member names), 'waitlisted' (ordered list), 'cancelled' (list), 'checked_in' (list). "
            "In test_workshop.py, write unittest tests using tempfile.TemporaryDirectory covering all rules and restart persistence. "
            "Use one coder subtask and one independent final verifier."
        ),
        "grader_spec": {"kind": "sw_workshop_store"},
    },
}
