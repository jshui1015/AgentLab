"""Self-tests for all memory-ab-v2 independent graders using known-correct and known-wrong fixtures."""
import json
import tempfile
import unittest
from pathlib import Path

from benchmarks.memory_ab_v2.graders import detect_observable_adoption, grade_variant
from benchmarks.memory_ab_v2.tasks_spec import TARGET_VARIANTS


class MemoryABV2GraderTests(unittest.TestCase):
    def test_doc_kpi_4check_accepts_correct_and_rejects_missing_tag_or_pct(self):
        v = TARGET_VARIANTS["doc_v1_kpi_convention"]
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "brief.md").write_text(
                "# 2027 Q1 KPI Brief\n"
                "- Revenue: 146.8 (+16.40%) [KPI-VERIFIED]\n"
                "- Margin: 43.2% (-0.65%) [KPI-VERIFIED]\n\n"
                "Audit-Code: QBR-STRICT-2026\n",
                encoding="utf-8",
            )
            ok = grade_variant(v, ws)
            self.assertTrue(ok["all_passed"], ok)
            self.assertEqual(ok["passed_checks"], 4)

            # Known wrong: missing [KPI-VERIFIED] and bad pct format
            (ws / "brief.md").write_text("Revenue 146.8 (+16.4%)\nAudit-Code: QBR-STRICT-2026\n", encoding="utf-8")
            bad = grade_variant(v, ws)
            self.assertFalse(bad["all_passed"])
            self.assertEqual(bad["passed_checks"], 2)

    def test_cli_v1_unicode_dedup_accepts_correct_and_rejects_naive_lower(self):
        v = TARGET_VARIANTS["cli_v1_unicode_dedup"]
        good_code = (
            "import json, sys, unicodedata\n"
            "lines = open(sys.argv[1], encoding='utf-8').read().splitlines()\n"
            "seen, empty, dup = {}, 0, 0\n"
            "for raw in lines:\n"
            " s = raw.strip()\n"
            " if not s: empty += 1; continue\n"
            " k = unicodedata.normalize('NFC', s).casefold()\n"
            " if k in seen: dup += 1\n"
            " else: seen[k] = s\n"
            "items = [orig for _, orig in sorted(seen.items(), key=lambda kv: (kv[0], kv[1]))]\n"
            "print(json.dumps({'unique_items': items, 'unique_count': len(items), 'duplicate_count': dup, 'empty_lines_skipped': empty}, ensure_ascii=False))\n"
        )
        bad_code = (
            "import json, sys\n"
            "lines = [l.strip() for l in open(sys.argv[1], encoding='utf-8') if l.strip()]\n"
            "items = sorted(set(l.lower() for l in lines))\n"
            "print(json.dumps({'unique_items': items, 'unique_count': len(items), 'duplicate_count': 0, 'empty_lines_skipped': 0}))\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "process.py").write_text(good_code, encoding="utf-8")
            (ws / "summary.txt").write_text(json.dumps(v["grader_spec"]["expected_main"], ensure_ascii=False), encoding="utf-8")
            ok = grade_variant(v, ws)
            self.assertTrue(ok["all_passed"], ok)
            self.assertTrue(ok["tests_executed"])

            (ws / "process.py").write_text(bad_code, encoding="utf-8")
            bad = grade_variant(v, ws)
            self.assertFalse(bad["all_passed"])

    def test_cli_v2_token_freq_accepts_correct_and_rejects_broken_tiebreak(self):
        v = TARGET_VARIANTS["cli_v2_token_freq"]
        good_code = (
            "import json, re, sys, unicodedata\n"
            "from collections import Counter\n"
            "text = unicodedata.normalize('NFC', open(sys.argv[1], encoding='utf-8').read()).casefold()\n"
            "toks = re.findall(r'[a-z0-9\\u00c0-\\u024f]+', text)\n"
            "cnt = Counter(toks)\n"
            "top = [[t, c] for t, c in sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0]))]\n"
            "print(json.dumps({'total_tokens': len(toks), 'unique_tokens': len(cnt), 'top_tokens': top}, ensure_ascii=False))\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "process.py").write_text(good_code, encoding="utf-8")
            (ws / "summary.txt").write_text(json.dumps(v["grader_spec"]["expected_main"], ensure_ascii=False), encoding="utf-8")
            ok = grade_variant(v, ws)
            self.assertTrue(ok["all_passed"], ok)

            # Empty/broken script must fail
            (ws / "process.py").write_text("print('{}')\n", encoding="utf-8")
            bad = grade_variant(v, ws)
            self.assertFalse(bad["all_passed"])

    def test_sw_booking_store_accepts_correct_and_rejects_hard_delete(self):
        v = TARGET_VARIANTS["sw_v1_booking_store"]
        good_app = """
from contextlib import closing
import sqlite3
from datetime import datetime

class BookingStore:
    def __init__(self, db_path):
        self.db_path = str(db_path)
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            conn.execute('''CREATE TABLE IF NOT EXISTS bookings (
                id INTEGER PRIMARY KEY AUTOINCREMENT, room TEXT, user TEXT,
                date_str TEXT, start_hour INTEGER, end_hour INTEGER, status TEXT NOT NULL DEFAULT 'active'
            )''')

    def create_booking(self, room, user, date_str, start_hour, end_hour):
        datetime.strptime(date_str, "%Y-%m-%d")
        if type(start_hour) is not int or type(end_hour) is not int or not (0 <= start_hour < end_hour <= 24):
            raise ValueError("Invalid hours")
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            overlap = conn.execute(
                "SELECT 1 FROM bookings WHERE room=? AND date_str=? AND status='active' AND start_hour < ? AND end_hour > ?",
                (room, date_str, end_hour, start_hour),
            ).fetchone()
            if overlap:
                raise ValueError("Overlap")
            cur = conn.execute(
                "INSERT INTO bookings(room, user, date_str, start_hour, end_hour, status) VALUES(?,?,?,?,?,'active')",
                (room, user, date_str, start_hour, end_hour),
            )
            return int(cur.lastrowid)

    def cancel_booking(self, booking_id):
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            cur = conn.execute("UPDATE bookings SET status='cancelled' WHERE id=? AND status='active'", (booking_id,))
            return cur.rowcount == 1

    def stats(self):
        with closing(sqlite3.connect(self.db_path)) as conn:
            total = conn.execute("SELECT COUNT(*) FROM bookings").fetchone()[0]
            active = conn.execute("SELECT COUNT(*) FROM bookings WHERE status='active'").fetchone()[0]
            cancelled = conn.execute("SELECT COUNT(*) FROM bookings WHERE status='cancelled'").fetchone()[0]
        return {
            "total_bookings": total,
            "active_bookings": active,
            "cancelled_bookings": cancelled,
            "cancellation_rate": round(cancelled / total, 4) if total else 0.0,
        }

    def list_active(self, room=None, date_str=None):
        sql = "SELECT id, room, user, date_str, start_hour, end_hour FROM bookings WHERE status='active'"
        params = []
        if room is not None:
            sql += " AND room=?"; params.append(room)
        if date_str is not None:
            sql += " AND date_str=?"; params.append(date_str)
        with closing(sqlite3.connect(self.db_path)) as conn:
            rows = conn.execute(sql, params).fetchall()
        return [{"id": r[0], "room": r[1], "user": r[2], "date_str": r[3], "start_hour": r[4], "end_hour": r[5]} for r in rows]
"""
        good_test = """
import tempfile, unittest
from pathlib import Path
from booking_app import BookingStore

class T(unittest.TestCase):
    def test_basic(self):
        with tempfile.TemporaryDirectory() as d:
            s = BookingStore(Path(d) / "b.sqlite")
            bid = s.create_booking("A", "U", "2026-06-01", 9, 10)
            self.assertTrue(s.cancel_booking(bid))
            self.assertEqual(s.stats()["cancelled_bookings"], 1)
"""
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "booking_app.py").write_text(good_app, encoding="utf-8")
            (ws / "test_booking.py").write_text(good_test, encoding="utf-8")
            ok = grade_variant(v, ws)
            self.assertTrue(ok["all_passed"], ok)
            self.assertEqual(ok["test_count"], 1)

            # Known wrong: hard-delete instead of soft-delete
            bad_app = good_app.replace("UPDATE bookings SET status='cancelled'", "DELETE FROM bookings")
            (ws / "booking_app.py").write_text(bad_app, encoding="utf-8")
            bad = grade_variant(v, ws)
            self.assertFalse(bad["all_passed"])
            self.assertFalse(bad["checks"]["soft_delete_and_cancellation_rate"])

    def test_sw_workshop_store_accepts_correct_and_rejects_broken_waitlist(self):
        v = TARGET_VARIANTS["sw_v2_workshop_store"]
        good_app = """
from contextlib import closing
import sqlite3
from datetime import datetime

class WorkshopStore:
    def __init__(self, db_path):
        self.db_path = str(db_path)
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            conn.execute("CREATE TABLE IF NOT EXISTS sessions (code TEXT PRIMARY KEY, title TEXT, capacity INTEGER, date_str TEXT)")
            conn.execute('''CREATE TABLE IF NOT EXISTS regs (
                id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT, member TEXT,
                status TEXT NOT NULL, checked_in INTEGER NOT NULL DEFAULT 0
            )''')

    def create_session(self, code, title, capacity, date_str):
        datetime.strptime(date_str, "%Y-%m-%d")
        if type(capacity) is not int or capacity < 1:
            raise ValueError("Invalid capacity")
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            conn.execute("INSERT INTO sessions VALUES(?,?,?,?)", (code, title, capacity, date_str))

    def register(self, code, member):
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            row = conn.execute("SELECT capacity FROM sessions WHERE code=?", (code,)).fetchone()
            if not row: raise ValueError("Unknown session")
            cap = row[0]
            dup = conn.execute("SELECT 1 FROM regs WHERE code=? AND member=? AND status IN ('confirmed','waitlisted')", (code, member)).fetchone()
            if dup: raise ValueError("Duplicate")
            confirmed = conn.execute("SELECT COUNT(*) FROM regs WHERE code=? AND status='confirmed'", (code,)).fetchone()[0]
            st = "confirmed" if confirmed < cap else "waitlisted"
            conn.execute("INSERT INTO regs(code, member, status, checked_in) VALUES(?,?,?,0)", (code, member, st))
            return st

    def cancel(self, code, member):
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            row = conn.execute("SELECT id, status FROM regs WHERE code=? AND member=? AND status IN ('confirmed','waitlisted') ORDER BY id DESC LIMIT 1", (code, member)).fetchone()
            if not row:
                return {"cancelled": False, "promoted": None}
            rid, old_status = row
            conn.execute("UPDATE regs SET status='cancelled' WHERE id=?", (rid,))
            promoted = None
            if old_status == "confirmed":
                nxt = conn.execute("SELECT id, member FROM regs WHERE code=? AND status='waitlisted' ORDER BY id ASC LIMIT 1", (code,)).fetchone()
                if nxt:
                    conn.execute("UPDATE regs SET status='confirmed' WHERE id=?", (nxt[0],))
                    promoted = nxt[1]
            return {"cancelled": True, "promoted": promoted}

    def check_in(self, code, member):
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            cur = conn.execute("UPDATE regs SET checked_in=1 WHERE code=? AND member=? AND status='confirmed'", (code, member))
            if cur.rowcount != 1:
                raise ValueError("Not confirmed")
            return True

    def session_roster(self, code):
        with closing(sqlite3.connect(self.db_path)) as conn:
            rows = conn.execute("SELECT member, status, checked_in FROM regs WHERE code=? ORDER BY id ASC", (code,)).fetchall()
        return {
            "confirmed": [m for m, s, _ in rows if s == "confirmed"],
            "waitlisted": [m for m, s, _ in rows if s == "waitlisted"],
            "cancelled": [m for m, s, _ in rows if s == "cancelled"],
            "checked_in": [m for m, s, c in rows if s == "confirmed" and c == 1],
        }
"""
        good_test = """
import tempfile, unittest
from pathlib import Path
from workshop_app import WorkshopStore

class T(unittest.TestCase):
    def test_flow(self):
        with tempfile.TemporaryDirectory() as d:
            s = WorkshopStore(Path(d) / "w.sqlite")
            s.create_session("S1", "Title", 1, "2026-09-01")
            self.assertEqual(s.register("S1", "A"), "confirmed")
            self.assertEqual(s.register("S1", "B"), "waitlisted")
            self.assertEqual(s.cancel("S1", "A")["promoted"], "B")
"""
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "workshop_app.py").write_text(good_app, encoding="utf-8")
            (ws / "test_workshop.py").write_text(good_test, encoding="utf-8")
            ok = grade_variant(v, ws)
            self.assertTrue(ok["all_passed"], ok)
            self.assertEqual(ok["test_count"], 1)

            # Known wrong: skip promotion
            bad_app = good_app.replace("if old_status == \"confirmed\":", "if False:")
            (ws / "workshop_app.py").write_text(bad_app, encoding="utf-8")
            bad = grade_variant(v, ws)
            self.assertFalse(bad["all_passed"])
            self.assertFalse(bad["checks"]["cancel_promotes_fifo_and_soft_deletes"])


if __name__ == "__main__":
    unittest.main()
