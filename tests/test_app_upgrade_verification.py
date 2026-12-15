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
        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)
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
        with self.assertRaisesRegex(ValueError, "Expected text"):
            _verify_restored_app(origin, {
                "health_path": "/",
                "feature_entries": [{"name": "Dashboard", "path": "/dashboard", "visible_text": "Nonexistent KPI"}],
            })


if __name__ == "__main__":
    unittest.main()
