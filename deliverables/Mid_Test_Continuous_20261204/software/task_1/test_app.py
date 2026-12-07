"""Tests for the meeting room booking app (Flask test client).

Run:  python test_app.py

The app reads its SQLite location from $AGENTLAB_DATA_DIR at import time, so a
private temporary directory is configured before importing app.
"""
import json
import os
import tempfile
import threading
import unittest

_TMP = tempfile.TemporaryDirectory()
os.environ["AGENTLAB_DATA_DIR"] = _TMP.name

import app as app_module  # noqa: E402

DATE = "2030-01-15"


class BookingAppTests(unittest.TestCase):
    def setUp(self):
        # Fresh database per test: drop the file and re-run schema + seed.
        db_path = app_module.DB_PATH
        for suffix in ("", "-wal", "-shm"):
            try:
                os.remove(db_path + suffix)
            except FileNotFoundError:
                pass
        app_module.init_db()
        self.client = app_module.app.test_client()

    # ------------------------------------------------------------ helpers
    def book(self, room_id, start, end, booker="Sam", date=DATE):
        return self.client.post(
            "/api/bookings",
            data=json.dumps({"room_id": room_id, "date": date, "start": start,
                             "end": end, "booker": booker}),
            content_type="application/json",
        )

    def availability(self, date=DATE):
        resp = self.client.get("/api/availability?date=" + date)
        self.assertEqual(resp.status_code, 200)
        return resp.get_json()

    def slot(self, room_name, start, date=DATE):
        data = self.availability(date)
        room = next(r for r in data["rooms"] if r["name"] == room_name)
        return next(s for s in room["slots"] if s["start"] == start)

    def room_id(self, name):
        rooms = self.client.get("/api/rooms").get_json()["rooms"]
        return next(r["id"] for r in rooms if r["name"] == name)

    # ------------------------------------------------------------ tests
    def test_three_rooms_seeded(self):
        rooms = self.client.get("/api/rooms").get_json()["rooms"]
        self.assertEqual([r["name"] for r in rooms], ["Aurora", "Birch", "Cedar"])
        self.assertTrue(all(isinstance(r["capacity"], int) for r in rooms))

    def test_index_page_has_instructions(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("How to use", html)
        self.assertIn("Book a room", html)
        self.assertIn("confirm(", html)  # cancellation confirmation dialog

    def test_availability_rendering(self):
        data = self.availability()
        self.assertTrue(data["ok"])
        self.assertEqual(len(data["rooms"]), 3)
        aurora = next(r for r in data["rooms"] if r["name"] == "Aurora")
        # 08:00-20:00 in 30-minute slots == 24 slots
        self.assertEqual(len(aurora["slots"]), 24)
        self.assertEqual(aurora["slots"][0]["start"], "08:00")
        self.assertEqual(aurora["slots"][-1]["end"], "20:00")
        self.assertTrue(all(s["free"] for s in aurora["slots"]))

    def test_booking_succeeds_and_appears(self):
        rid = self.room_id("Birch")
        resp = self.book(rid, "09:00", "10:00", booker="Alice")
        self.assertEqual(resp.status_code, 201, resp.get_data(as_text=True))
        body = resp.get_json()
        self.assertTrue(body["ok"])
        self.assertEqual(body["booking"]["booker"], "Alice")

        for start in ("09:00", "09:30"):
            s = self.slot("Birch", start)
            self.assertFalse(s["free"])
            self.assertEqual(s["booker"], "Alice")
        self.assertTrue(self.slot("Birch", "10:00")["free"])
        # Other rooms unaffected
        self.assertTrue(self.slot("Aurora", "09:00")["free"])

    def test_overlap_rejected_no_duplicate(self):
        rid = self.room_id("Cedar")
        self.assertEqual(self.book(rid, "10:00", "11:00", "Alice").status_code, 201)
        resp = self.book(rid, "10:30", "11:30", "Bob")
        self.assertEqual(resp.status_code, 409)
        body = resp.get_json()
        self.assertFalse(body["ok"])
        self.assertIn("already booked", body["error"])

        bookings = self.client.get("/api/bookings?date=" + DATE).get_json()["bookings"]
        self.assertEqual(len(bookings), 1)
        self.assertEqual(bookings[0]["booker"], "Alice")
        self.assertEqual(self.slot("Cedar", "10:30")["booker"], "Alice")

    def test_adjacent_booking_allowed(self):
        rid = self.room_id("Aurora")
        self.assertEqual(self.book(rid, "09:00", "10:00", "Alice").status_code, 201)
        self.assertEqual(self.book(rid, "10:00", "11:00", "Bob").status_code, 201)

    def test_invalid_inputs_rejected(self):
        rid = self.room_id("Aurora")
        self.assertEqual(self.book(rid, "09:15", "10:00").status_code, 400)
        self.assertEqual(self.book(rid, "10:00", "09:00").status_code, 400)
        self.assertEqual(self.book(rid, "09:00", "10:00", booker="").status_code, 400)
        self.assertEqual(self.book(rid, "09:00", "10:00", date="not-a-date").status_code, 400)

    def test_cancellation_removes_from_availability(self):
        rid = self.room_id("Birch")
        created = self.book(rid, "13:00", "14:00", "Alice").get_json()["booking"]
        self.assertFalse(self.slot("Birch", "13:00")["free"])

        resp = self.client.post("/api/bookings/%d/cancel" % created["id"])
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.get_json()["ok"])

        self.assertTrue(self.slot("Birch", "13:00")["free"])
        self.assertTrue(self.slot("Birch", "13:30")["free"])
        bookings = self.client.get("/api/bookings?date=" + DATE).get_json()["bookings"]
        self.assertEqual(bookings, [])

        # Cancelling again reports not found
        again = self.client.post("/api/bookings/%d/cancel" % created["id"])
        self.assertEqual(again.status_code, 404)

    def test_bookings_filter_by_room(self):
        aurora = self.room_id("Aurora")
        birch = self.room_id("Birch")
        self.book(aurora, "09:00", "09:30", "Alice")
        self.book(birch, "09:00", "09:30", "Bob")
        rows = self.client.get(
            "/api/bookings?date=%s&room_id=%d" % (DATE, birch)
        ).get_json()["bookings"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["booker"], "Bob")

    def test_concurrent_overlapping_requests_one_wins(self):
        rid = self.room_id("Cedar")
        results = []
        barrier = threading.Barrier(6)

        def attempt(i):
            client = app_module.app.test_client()
            barrier.wait()
            resp = client.post(
                "/api/bookings",
                data=json.dumps({"room_id": rid, "date": DATE, "start": "15:00",
                                 "end": "16:00", "booker": "user%d" % i}),
                content_type="application/json",
            )
            results.append(resp.status_code)

        threads = [threading.Thread(target=attempt, args=(i,)) for i in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(results.count(201), 1, results)
        self.assertEqual(results.count(409), 5, results)
        bookings = self.client.get(
            "/api/bookings?date=%s&room_id=%d" % (DATE, rid)
        ).get_json()["bookings"]
        self.assertEqual(len(bookings), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
