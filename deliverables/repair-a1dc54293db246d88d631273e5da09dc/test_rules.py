"""Automated evidence for the workshop registration rules.

Runs against the real HTTP server (app.create_server) on an ephemeral port with a
private temporary SQLite database, so template rendering, routing, form handling
and persistence are all exercised. Prints PASS/FAIL per check and a summary.

Run with:  python test_rules.py
Exit code 0 means every check passed.
"""

import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request

import app
from db import WorkshopDB


class ServerCase(unittest.TestCase):
    """Base class: fresh temp DB + running server per test."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self._tmp.name, "test.db")
        self.server = app.create_server(host="127.0.0.1", port=0, db_path=self.db_path)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self._tmp.cleanup()

    def url(self, path):
        return "http://127.0.0.1:%d%s" % (self.port, path)

    def get(self, path):
        try:
            with urllib.request.urlopen(self.url(path), timeout=10) as resp:
                return resp.status, resp.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode("utf-8")

    def post(self, path, data):
        body = urllib.parse.urlencode(data).encode("utf-8")
        req = urllib.request.Request(self.url(path), data=body, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, resp.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode("utf-8")

    def db(self):
        return WorkshopDB(self.db_path)

    def session_id(self, title_fragment):
        with self.db() as db:
            for s in db.list_sessions():
                if title_fragment in s["title"]:
                    return s["id"]
        raise AssertionError("session not found: %s" % title_fragment)


class Rule1MemberFlow(ServerCase):
    """Rule 1: view sessions, register, cancel, see confirmed vs waiting status."""

    def test_index_lists_three_sessions_with_capacity(self):
        status, body = self.get("/")
        self.assertEqual(status, 200)
        self.assertIn("Workshop Registration", body)
        self.assertIn("Session A: Intro to Python", body)
        self.assertIn("Session B: Data with SQLite", body)
        self.assertIn("Session C: Web Basics (FULL)", body)
        self.assertIn("FULL", body)

    def test_register_confirmed_then_cancel(self):
        sid = self.session_id("Session A")
        status, _ = self.post("/register", {"session_id": sid, "member": "zoe"})
        self.assertEqual(status, 200)
        _, body = self.get("/session/%d?member=zoe" % sid)
        self.assertIn("confirmed", body.lower())
        with self.db() as db:
            st = db.member_status(sid, "zoe")
        self.assertEqual(st["status"], "confirmed")

        status, _ = self.post("/cancel", {"session_id": sid, "member": "zoe"})
        self.assertEqual(status, 200)
        with self.db() as db:
            self.assertIsNone(db.member_status(sid, "zoe"))

    def test_waiting_status_visible(self):
        sid = self.session_id("Session C")
        _, body = self.get("/session/%d?member=frank" % sid)
        self.assertIn("waiting list", body.lower())


class Rule2Duplicate(ServerCase):
    """Rule 2: duplicate registration for the same session is rejected."""

    def test_duplicate_rejected_with_message(self):
        sid = self.session_id("Session A")
        status, body = self.post("/register", {"session_id": sid, "member": "alice"})
        self.assertEqual(status, 400)
        self.assertIn("already registered", body.lower())
        with self.db() as db:
            confirmed = [p["member"] for p in db.participants(sid)["confirmed"]]
        self.assertEqual(confirmed.count("alice"), 1)

    def test_duplicate_on_full_session_rejected(self):
        sid = self.session_id("Session C")
        status, body = self.post("/register", {"session_id": sid, "member": "frank"})
        self.assertEqual(status, 400)
        self.assertIn("already registered", body.lower())


class Rule3WaitingList(ServerCase):
    """Rule 3: full session -> ordered waiting list; cancel promotes earliest."""

    def test_seeded_full_session_has_ordered_waiting(self):
        sid = self.session_id("Session C")
        with self.db() as db:
            s = db.get_session(sid)
            parts = db.participants(sid)
        self.assertEqual(len(parts["confirmed"]), s["capacity"])
        self.assertEqual([p["member"] for p in parts["waiting"]], ["frank", "grace"])

    def test_new_registration_joins_waiting_in_order(self):
        sid = self.session_id("Session C")
        status, _ = self.post("/register", {"session_id": sid, "member": "heidi"})
        self.assertEqual(status, 200)
        with self.db() as db:
            waiting = [p["member"] for p in db.participants(sid)["waiting"]]
            st = db.member_status(sid, "heidi")
        self.assertEqual(waiting, ["frank", "grace", "heidi"])
        self.assertEqual(st["status"], "waiting")

    def test_cancel_confirmed_promotes_earliest_waiting(self):
        sid = self.session_id("Session C")
        status, _ = self.post("/cancel", {"session_id": sid, "member": "dave"})
        self.assertEqual(status, 200)
        with self.db() as db:
            parts = db.participants(sid)
            frank = db.member_status(sid, "frank")
        confirmed = [p["member"] for p in parts["confirmed"]]
        waiting = [p["member"] for p in parts["waiting"]]
        self.assertIn("frank", confirmed)
        self.assertNotIn("dave", confirmed)
        self.assertEqual(waiting, ["grace"])
        self.assertEqual(frank["status"], "confirmed")

    def test_cancel_waiting_does_not_promote(self):
        sid = self.session_id("Session C")
        self.post("/cancel", {"session_id": sid, "member": "frank"})
        with self.db() as db:
            parts = db.participants(sid)
        self.assertEqual([p["member"] for p in parts["waiting"]], ["grace"])
        self.assertEqual(len(parts["confirmed"]), 2)


class Rule4Organizer(ServerCase):
    """Rule 4: organizer sees ordered participant lists and can check in."""

    def test_organizer_page_lists_participants(self):
        status, body = self.get("/organizer")
        self.assertEqual(status, 200)
        for name in ("alice", "bob", "carol", "dave", "erin", "frank", "grace"):
            self.assertIn(name, body)
        self.assertIn("Waiting list", body)

    def test_checkin_confirmed_persists(self):
        sid = self.session_id("Session A")
        status, _ = self.post("/organizer/checkin", {"session_id": sid, "member": "alice"})
        self.assertEqual(status, 200)
        with self.db() as db:
            st = db.member_status(sid, "alice")
        self.assertTrue(st["checked_in"])
        with WorkshopDB(self.db_path) as db:
            self.assertTrue(db.member_status(sid, "alice")["checked_in"])

    def test_checkin_waiting_rejected(self):
        sid = self.session_id("Session C")
        status, body = self.post("/organizer/checkin", {"session_id": sid, "member": "frank"})
        self.assertEqual(status, 400)
        self.assertIn("confirmed", body.lower())


class Persistence(ServerCase):
    """Registrations, waiting order and check-in survive a restart."""

    def test_state_survives_restart(self):
        sid = self.session_id("Session C")
        self.post("/register", {"session_id": sid, "member": "ivan"})
        self.post("/cancel", {"session_id": sid, "member": "dave"})
        self.post("/organizer/checkin", {"session_id": sid, "member": "frank"})

        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.server = app.create_server(host="127.0.0.1", port=0, db_path=self.db_path)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

        with self.db() as db:
            parts = db.participants(sid)
            frank = db.member_status(sid, "frank")
            ivan = db.member_status(sid, "ivan")
        confirmed = [p["member"] for p in parts["confirmed"]]
        waiting = [p["member"] for p in parts["waiting"]]
        self.assertIn("frank", confirmed)
        self.assertEqual(waiting, ["grace", "ivan"])
        self.assertTrue(frank["checked_in"])
        self.assertEqual(ivan["status"], "waiting")


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print("\nSummary: %d run, %d passed, %d failed, %d errors" % (
        result.testsRun,
        result.testsRun - len(result.failures) - len(result.errors),
        len(result.failures),
        len(result.errors),
    ))
    sys.exit(0 if result.wasSuccessful() else 1)
