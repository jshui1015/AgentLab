import json
import sqlite3
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from src.application.app_upgrades import (
    _verify_restored_app,
    compare_data_snapshots,
    inspect_sqlite_snapshot,
    verify_candidate_data,
)


def _make_db(path: Path, schema_sql: str, inserts=()):
    conn = sqlite3.connect(path)
    try:
        conn.executescript(schema_sql)
        for stmt in inserts:
            conn.execute(stmt)
        conn.commit()
    finally:
        conn.close()


class AppUpgradeVerificationTests(unittest.TestCase):
    def test_sqlite_snapshot_and_schema_row_compatibility_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            v1_dir = Path(tmp) / "v1"
            v2_ok_dir = Path(tmp) / "v2_ok"
            v2_lost_col = Path(tmp) / "v2_lost_col"
            v2_lost_rows = Path(tmp) / "v2_lost_rows"
            for d in (v1_dir, v2_ok_dir, v2_lost_col, v2_lost_rows):
                d.mkdir()

            _make_db(
                v1_dir / "bookings.sqlite",
                "CREATE TABLE bookings (id INTEGER PRIMARY KEY, room TEXT, guest TEXT);",
                [
                    "INSERT INTO bookings VALUES (1, 'Alpha', 'Alice')",
                    "INSERT INTO bookings VALUES (2, 'Beta', 'Bob')",
                ],
            )
            # Compatible V2: adds status column + new audit table + preserves all 2 rows
            _make_db(
                v2_ok_dir / "bookings.sqlite",
                "CREATE TABLE bookings (id INTEGER PRIMARY KEY, room TEXT, guest TEXT, status TEXT);"
                "CREATE TABLE audit_log (id INTEGER PRIMARY KEY, event TEXT);",
                [
                    "INSERT INTO bookings VALUES (1, 'Alpha', 'Alice', 'confirmed')",
                    "INSERT INTO bookings VALUES (2, 'Beta', 'Bob', 'confirmed')",
                    "INSERT INTO bookings VALUES (3, 'Gamma', 'Cara', 'cancelled')",
                ],
            )
            # Incompatible V2: dropped 'guest' column
            _make_db(
                v2_lost_col / "bookings.sqlite",
                "CREATE TABLE bookings (id INTEGER PRIMARY KEY, room TEXT);",
                [
                    "INSERT INTO bookings VALUES (1, 'Alpha')",
                    "INSERT INTO bookings VALUES (2, 'Beta')",
                ],
            )
            # Incompatible V2: lost rows (2 -> 1)
            _make_db(
                v2_lost_rows / "bookings.sqlite",
                "CREATE TABLE bookings (id INTEGER PRIMARY KEY, room TEXT, guest TEXT);",
                ["INSERT INTO bookings VALUES (1, 'Alpha', 'Alice')"],
            )

            snap_v1 = inspect_sqlite_snapshot(v1_dir)
            snap_v2_ok = inspect_sqlite_snapshot(v2_ok_dir)
            snap_v2_col = inspect_sqlite_snapshot(v2_lost_col)
            snap_v2_rows = inspect_sqlite_snapshot(v2_lost_rows)

            self.assertEqual(snap_v1["total_tables"], 1)
            self.assertEqual(snap_v1["total_rows"], 2)

            ok = compare_data_snapshots(snap_v1, snap_v2_ok)
            self.assertTrue(ok["compatible"], ok)
            self.assertEqual(ok["summary"]["rows_before"], 2)
            self.assertEqual(ok["summary"]["rows_after"], 3)

            col_res = compare_data_snapshots(snap_v1, snap_v2_col)
            self.assertFalse(col_res["compatible"])
            self.assertTrue(any("lost column" in issue for issue in col_res["issues"]))

            row_res = compare_data_snapshots(snap_v1, snap_v2_rows)
            self.assertFalse(row_res["compatible"])
            self.assertTrue(any("lost rows" in issue for issue in row_res["issues"]))

    def test_rollback_business_verification_checks_feature_routes_and_rejects_tracebacks(self):
        responses = {
            "/": (200, "<html><body><h1>Meeting Rooms</h1></body></html>"),
            "/dashboard": (200, "<html><body><h2>Utilization Dashboard</h2></body></html>"),
            "/broken": (200, "Traceback (most recent call last):\n  ZeroDivisionError"),
        }

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                code, body = responses.get(self.path, (404, "Not Found"))
                self.send_response(code)
                self.end_headers()
                self.wfile.write(body.encode("utf-8"))

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        origin = f"http://127.0.0.1:{port}/"

        # All declared entries healthy and contain expected visible_text
        ok = _verify_restored_app(origin, {
            "health_path": "/",
            "feature_entries": [
                {"name": "Dashboard", "path": "/dashboard", "visible_text": "Utilization Dashboard"},
            ],
        })
        self.assertTrue(ok["passed"])
        self.assertEqual(len(ok["checked_entries"]), 2)

        # HTTP 200 with Python traceback must FAIL rollback business check!
        with self.assertRaisesRegex(ValueError, "failed feature regression"):
            _verify_restored_app(origin, {
                "health_path": "/",
                "feature_entries": [{"name": "Broken", "path": "/broken"}],
            })

        # Missing expected visible_text must FAIL rollback business check!
        with self.assertRaisesRegex(ValueError, "Expected visible text"):
            _verify_restored_app(origin, {
                "health_path": "/",
                "feature_entries": [{"name": "Dashboard", "path": "/dashboard", "visible_text": "Nonexistent KPI"}],
            })

        # Root feature entry matching health_path AND list-typed visible_text MUST be verified (never skipped!)
        ok_root_list = _verify_restored_app(origin, {
            "health_path": "/",
            "feature_entries": [
                {"name": "Home", "path": "/", "visible_text": ["Meeting Rooms"]},
                {"name": "Dashboard", "path": "/dashboard", "visible_text": ["Utilization Dashboard"]},
            ],
        })
        self.assertTrue(ok_root_list["passed"])

        # Controlled fault: root '/' and '/dashboard' return HTTP 200 with wrong content -> MUST FAIL!
        with self.assertRaisesRegex(ValueError, "Expected visible text"):
            _verify_restored_app(origin, {
                "health_path": "/",
                "feature_entries": [
                    {"name": "Home", "path": "/", "visible_text": ["Workshop Sessions", "Python Basics"]},
                    {"name": "Dashboard", "path": "/dashboard", "visible_text": ["Organizer Check-In"]},
                ],
            })

    def test_sqlite_snapshot_handles_hash_character_in_directory_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            special_dir = Path(tmp) / "sample#1"
            special_dir.mkdir()
            _make_db(
                special_dir / "test.db",
                "CREATE TABLE sessions (id INTEGER PRIMARY KEY, title TEXT);",
                [
                    "INSERT INTO sessions VALUES (1, 'Python Basics')",
                    "INSERT INTO sessions VALUES (2, 'Git Workflows')",
                ],
            )
            snap = inspect_sqlite_snapshot(special_dir)
            self.assertEqual(snap["total_tables"], 1)
            self.assertEqual(snap["total_rows"], 2)
            self.assertTrue(snap["databases"]["test.db"]["integrity_ok"])

    def test_verify_candidate_data_enforces_snapshot_comparison_before_cutover(self):
        before = {
            "databases": {
                "app.sqlite": {
                    "integrity_ok": True,
                    "tables": {"bookings": {"columns": ["id", "room", "guest"], "row_count": 3}},
                }
            },
            "total_tables": 1,
            "total_rows": 3,
        }
        record = {"target_volume": "agentlab-app-v2-data", "data_snapshot_before": before}

        after_ok = {
            "databases": {
                "app.sqlite": {
                    "integrity_ok": True,
                    "tables": {"bookings": {"columns": ["id", "room", "guest", "status"], "row_count": 3}},
                }
            },
            "total_tables": 1,
            "total_rows": 3,
        }
        after_bad = {
            "databases": {
                "app.sqlite": {
                    "integrity_ok": True,
                    "tables": {"bookings": {"columns": ["id", "room"], "row_count": 1}},
                }
            },
            "total_tables": 1,
            "total_rows": 1,
        }

        def fake_docker_ok(*args):
            if args and args[0] == "run":
                return "AGENTLAB_DATA_SNAPSHOT:" + json.dumps(after_ok)
            return ""

        def fake_docker_bad(*args):
            if args and args[0] == "run":
                return "AGENTLAB_DATA_SNAPSHOT:" + json.dumps(after_bad)
            return ""

        checked = verify_candidate_data(record, "run-v2", "img-1", fake_docker_ok)
        self.assertTrue(checked["data_compatibility"]["compatible"])
        self.assertEqual(checked["data_snapshot_after"]["total_rows"], 3)

        with self.assertRaisesRegex(ValueError, "Upgrade data migration check failed"):
            verify_candidate_data(record, "run-v2", "img-1", fake_docker_bad)

        # Missing / CAPTURE_FAILED / empty-dict {} pre-upgrade snapshot MUST block unverified cutover
        with self.assertRaisesRegex(ValueError, "refusing unverified cutover"):
            verify_candidate_data({"target_volume": "agentlab-app-v2-data", "data_snapshot_status": "CAPTURE_FAILED"}, "run-v2", "img-1", fake_docker_ok)
        with self.assertRaisesRegex(ValueError, "refusing unverified cutover"):
            verify_candidate_data({"target_volume": "agentlab-app-v2-data"}, "run-v2", "img-1", fake_docker_ok)
        with self.assertRaisesRegex(ValueError, "refusing unverified cutover"):
            verify_candidate_data({"target_volume": "agentlab-app-v2-data", "data_snapshot_before": {}}, "run-v2", "img-1", fake_docker_ok)

        # Explicitly confirmed empty DB (VERIFIED_EMPTY) is allowed cleanly
        empty_ok = verify_candidate_data(
            {"target_volume": "agentlab-app-v2-data", "data_snapshot_status": "VERIFIED_EMPTY",
             "data_snapshot_before": {"databases": {}, "total_tables": 0, "total_rows": 0}},
            "run-v2", "img-1", fake_docker_ok,
        )
        self.assertTrue(empty_ok["data_compatibility"]["compatible"])

    def test_rollback_ignores_html_comments_scripts_and_hidden_elements_and_detects_silent_row_mutation(self):
        spoofed_html = (
            "<html><body><h1>Wrong page</h1>"
            "<!-- Workshop Sessions Participants -->"
            "<div style='display:none'>Workshop Sessions</div>"
            "<script>const label = 'Workshop Sessions';</script>"
            "</body></html>"
        )

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(spoofed_html.encode("utf-8"))

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        with self.assertRaisesRegex(ValueError, "Expected visible text"):
            _verify_restored_app(f"http://127.0.0.1:{port}/", {
                "health_path": "/",
                "feature_entries": [{"name": "Home", "path": "/", "visible_text": ["Workshop Sessions"]}],
            })

        # Silent content mutation with identical row count & schema MUST be detected via content_sha256
        with tempfile.TemporaryDirectory() as tmp:
            d1, d2 = Path(tmp) / "v1", Path(tmp) / "v2"
            d1.mkdir(); d2.mkdir()
            _make_db(d1 / "a.sqlite", "CREATE TABLE u (id INTEGER, name TEXT);", ["INSERT INTO u VALUES (1, 'Alice')"])
            _make_db(d2 / "a.sqlite", "CREATE TABLE u (id INTEGER, name TEXT);", ["INSERT INTO u VALUES (1, 'Mallory')"])
            res = compare_data_snapshots(inspect_sqlite_snapshot(d1), inspect_sqlite_snapshot(d2))
            self.assertFalse(res["compatible"])
            self.assertTrue(any("lost or modified" in issue for issue in res["issues"]))

        # Delete Ann + Insert Charlie (row count increases 1->2, even with new column!) MUST STILL detect lost Ann!
        with tempfile.TemporaryDirectory() as tmp:
            d1, d2 = Path(tmp) / "v1", Path(tmp) / "v2"
            d1.mkdir(); d2.mkdir()
            _make_db(d1 / "a.sqlite", "CREATE TABLE u (id INTEGER, name TEXT);", ["INSERT INTO u VALUES (1, 'Ann')"])
            _make_db(
                d2 / "a.sqlite",
                "CREATE TABLE u (id INTEGER, name TEXT, role TEXT);",
                ["INSERT INTO u VALUES (1, 'Bob', 'member')", "INSERT INTO u VALUES (2, 'Charlie', 'member')"],
            )
            snap1 = inspect_sqlite_snapshot(d1)
            # Zero plaintext PII persisted in snapshot!
            self.assertNotIn("Ann", json.dumps(snap1))
            self.assertNotIn("rows", snap1["databases"]["a.sqlite"]["tables"]["u"])
            snap2 = inspect_sqlite_snapshot(d2, projected_columns={"a.sqlite": {"u": ["id", "name"]}})
            res = compare_data_snapshots(snap1, snap2)
            self.assertFalse(res["compatible"])
            self.assertTrue(any("lost or modified 1 historical row" in issue for issue in res["issues"]))

    def test_large_table_over_2000_rows_and_blob_columns_are_fully_verified(self):
        with tempfile.TemporaryDirectory() as tmp:
            d1, d2 = Path(tmp) / "v1", Path(tmp) / "v2"
            d1.mkdir(); d2.mkdir()
            # 2,001 rows in V1 -> 2,002 rows in V2 with 1 historical row silently modified
            c1 = sqlite3.connect(d1 / "big.sqlite")
            c1.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, label TEXT, raw BLOB)")
            c1.executemany("INSERT INTO items VALUES (?, ?, ?)", [(i, f"item-{i}", b"\x00\xff" + str(i).encode()) for i in range(2001)])
            c1.commit(); c1.close()

            c2 = sqlite3.connect(d2 / "big.sqlite")
            c2.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, label TEXT, raw BLOB)")
            rows2 = [(i, f"item-{i}", b"\x00\xff" + str(i).encode()) for i in range(2002)]
            rows2[500] = (500, "TAMPERED-500", b"\x00\xff500")
            c2.executemany("INSERT INTO items VALUES (?, ?, ?)", rows2)
            c2.commit(); c2.close()

            snap1 = inspect_sqlite_snapshot(d1)
            snap2 = inspect_sqlite_snapshot(d2)
            self.assertEqual(snap1["total_rows"], 2001)
            self.assertEqual(snap2["total_rows"], 2002)
            self.assertNotIn("TAMPERED-500", json.dumps(snap2))
            cmp_res = compare_data_snapshots(snap1, snap2)
            self.assertFalse(cmp_res["compatible"])
            self.assertTrue(any("lost or modified 1 historical row" in issue for issue in cmp_res["issues"]))

    def test_visible_text_handles_html5_void_elements_and_css_hidden_classes(self):
        from src.application.app_upgrades import extract_visible_text

        normal_html5 = (
            '<!doctype html><html lang="en"><head>'
            '<meta charset="utf-8"><link rel="stylesheet" href="/style.css">'
            '<title>Workshop Registration</title>'
            '<style>.secret { display: none; } div.compound-hide { display: none; } #ghost { visibility: hidden; }</style>'
            '</head><body>'
            '<h1>Workshop Registration</h1><br><img src="/logo.png"><input type="text">'
            '<div class="secret">Hidden Secret</div>'
            '<div class="compound-hide">Compound Hidden</div>'
            '<span id="ghost">Ghost Text</span>'
            '<p>Python Basics</p>'
            '</body></html>'
        )
        visible = extract_visible_text(normal_html5)
        self.assertIn("Workshop Registration", visible)
        self.assertIn("Python Basics", visible)
        self.assertNotIn("Hidden Secret", visible)
        self.assertNotIn("Compound Hidden", visible)
        self.assertNotIn("Ghost Text", visible)


if __name__ == "__main__":
    unittest.main()
