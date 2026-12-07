import os
import tempfile
import unittest

_TMP = tempfile.TemporaryDirectory()
_DB = os.path.join(_TMP.name, "qa_meeting.db")
os.environ["MEETING_DB_PATH"] = _DB

import app as app_module


class IndependentQA(unittest.TestCase):
    def setUp(self):
        os.environ["MEETING_DB_PATH"] = _DB
        app_module.init_db()
        import sqlite3
        conn = sqlite3.connect(_DB, timeout=30)
        conn.execute("DELETE FROM bookings")
        conn.commit()
        conn.close()
        self.app = app_module.create_app()
        self.app.config.update(TESTING=True)
        self.client = self.app.test_client()

    def book(self, room="Room A", date="2031-03-10", start="09:00", end="10:00", booker="Alice"):
        return self.client.post("/api/bookings", json={"room": room, "date": date, "start": start, "end": end, "booker": booker})

    def test_four_rooms(self):
        rooms = self.client.get("/api/rooms").get_json()["rooms"]
        self.assertEqual([r["name"] for r in rooms], ["Room A", "Room B", "Room C", "Room D"])

    def test_fresh_booking_201(self):
        r = self.book()
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        b = r.get_json()["booking"]
        self.assertEqual((b["room"], b["date"], b["start"], b["end"], b["booker"]), ("Room A", "2031-03-10", "09:00", "10:00", "Alice"))

    def test_overlap_variants_409(self):
        self.assertEqual(self.book().status_code, 201)
        for s, e in [("09:00", "10:00"), ("09:30", "10:30"), ("08:30", "10:30")]:
            self.assertEqual(self.book(start=s, end=e, booker="Bob").status_code, 409, (s, e))
        self.assertEqual(len(self.client.get("/api/bookings").get_json()["bookings"]), 1)

    def test_adjacent_ok(self):
        self.assertEqual(self.book(start="09:00", end="10:00").status_code, 201)
        self.assertEqual(self.book(start="10:00", end="11:00", booker="Bob").status_code, 201)

    def test_boundaries(self):
        self.assertEqual(self.book(start="08:00", end="08:30").status_code, 201)
        self.assertEqual(self.book(start="17:30", end="18:00", booker="B").status_code, 201)
        self.assertEqual(self.book(start="07:30", end="08:00", booker="C").status_code, 400)
        self.assertEqual(self.book(start="17:30", end="18:30", booker="C").status_code, 400)

    def test_invalid_inputs(self):
        self.assertEqual(self.book(start="10:00", end="10:00").status_code, 400)
        self.assertEqual(self.book(start="11:00", end="10:00").status_code, 400)
        self.assertEqual(self.book(start="09:15", end="10:00").status_code, 400)
        self.assertEqual(self.book(date="2031-13-01").status_code, 400)
        self.assertEqual(self.book(booker="   ").status_code, 400)
        self.assertEqual(self.book(room="Room Z").status_code, 400)
        self.assertEqual(self.client.get("/api/bookings").get_json()["bookings"], [])

    def test_availability_and_cancel(self):
        r = self.book(start="09:00", end="10:00")
        self.assertEqual(r.status_code, 201)
        bid = r.get_json()["booking"]["id"]
        data = self.client.get("/api/availability?date=2031-03-10").get_json()
        room_a = [x for x in data["rooms"] if x["room"] == "Room A"][0]
        slots = {s["start"]: s for s in room_a["slots"]}
        self.assertFalse(slots["09:00"]["free"])
        self.assertFalse(slots["09:30"]["free"])
        self.assertTrue(slots["10:00"]["free"])
        self.assertEqual(self.client.post("/api/bookings/%d/cancel" % bid).status_code, 200)
        data = self.client.get("/api/availability?date=2031-03-10").get_json()
        room_a = [x for x in data["rooms"] if x["room"] == "Room A"][0]
        slots = {s["start"]: s for s in room_a["slots"]}
        self.assertTrue(slots["09:00"]["free"])
        self.assertEqual(self.book(start="09:00", end="10:00", booker="Bob").status_code, 201)
        self.assertEqual(self.client.post("/api/bookings/999999/cancel").status_code, 404)

    def test_persistence_reopen(self):
        self.assertEqual(self.book(booker="Persist").status_code, 201)
        import sqlite3
        conn = sqlite3.connect(_DB, timeout=30)
        try:
            rows = conn.execute("SELECT booker FROM bookings").fetchall()
        finally:
            conn.close()
        self.assertEqual([r[0] for r in rows], ["Persist"])

    def test_static_css_served(self):
        r = self.client.get("/static/style.css")
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/css", r.headers.get("Content-Type", ""))
        self.assertTrue(len(r.get_data()) > 0)

    def test_index_references_css(self):
        body = self.client.get("/").get_data(as_text=True)
        self.assertIn("/static/style.css", body)
        for name in ["Room A", "Room B", "Room C", "Room D"]:
            self.assertIn(name, body)


if __name__ == "__main__":
    unittest.main()
