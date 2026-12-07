import os
import tempfile
import unittest
import inspect
import sqlite3

_TMP = tempfile.TemporaryDirectory()
_DB = os.path.join(_TMP.name, "qa_meeting.db")
os.environ["MEETING_DB_PATH"] = _DB

import app as app_module

DATE = "2031-03-10"


def fresh_client():
    os.environ["MEETING_DB_PATH"] = _DB
    app_module.init_db()
    conn = sqlite3.connect(_DB, timeout=30)
    try:
        conn.execute("DELETE FROM bookings")
        conn.commit()
    finally:
        conn.close()
    application = app_module.create_app()
    application.config.update(TESTING=True)
    return application.test_client()


def book(c, room="Room A", date=DATE, start="09:00", end="10:00", booker="Alice"):
    return c.post("/api/bookings", json={"room": room, "date": date, "start": start, "end": end, "booker": booker})


class IndependentQA(unittest.TestCase):
    def setUp(self):
        self.c = fresh_client()

    def test_rooms_four(self):
        r = self.c.get("/api/rooms")
        self.assertEqual(r.status_code, 200)
        names = [x["name"] for x in r.get_json()["rooms"]]
        self.assertEqual(names, ["Room A", "Room B", "Room C", "Room D"])

    def test_index_renders_and_references_css(self):
        r = self.c.get("/")
        self.assertEqual(r.status_code, 200)
        body = r.get_data(as_text=True)
        self.assertIn("/static/style.css", body)
        for n in ["Room A", "Room B", "Room C", "Room D"]:
            self.assertIn(n, body)

    def test_css_served(self):
        r = self.c.get("/static/style.css")
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/css", r.headers.get("Content-Type", ""))
        self.assertTrue(len(r.get_data()) > 0)

    def test_valid_booking_and_persistence(self):
        r = book(self.c)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        bid = r.get_json()["booking"]["id"]
        self.assertTrue(bid)
        conn = sqlite3.connect(_DB)
        try:
            row = conn.execute("SELECT booker, start_min, end_min FROM bookings WHERE id=?", (bid,)).fetchone()
        finally:
            conn.close()
        self.assertEqual(row[0], "Alice")
        self.assertEqual(row[1], 540)
        self.assertEqual(row[2], 600)

    def test_overlap_rejected(self):
        self.assertEqual(book(self.c, start="09:00", end="10:00").status_code, 201)
        self.assertEqual(book(self.c, start="09:30", end="10:30", booker="B").status_code, 409)
        self.assertEqual(book(self.c, start="08:30", end="09:30", booker="B").status_code, 409)
        self.assertEqual(book(self.c, start="09:00", end="10:00", booker="B").status_code, 409)
        self.assertEqual(len(self.c.get("/api/bookings").get_json()["bookings"]), 1)

    def test_adjacent_allowed(self):
        self.assertEqual(book(self.c, start="09:00", end="10:00").status_code, 201)
        self.assertEqual(book(self.c, start="10:00", end="11:00", booker="B").status_code, 201)
        self.assertEqual(book(self.c, room="Room B", start="09:00", end="10:00", booker="C").status_code, 201)

    def test_invalid_inputs(self):
        self.assertEqual(book(self.c, start="10:00", end="10:00").status_code, 400)
        self.assertEqual(book(self.c, start="11:00", end="10:00").status_code, 400)
        self.assertEqual(book(self.c, start="09:15", end="10:00").status_code, 400)
        self.assertEqual(book(self.c, date="bad").status_code, 400)
        self.assertEqual(book(self.c, booker="  ").status_code, 400)
        self.assertEqual(book(self.c, room="Room Z").status_code, 400)
        self.assertEqual(book(self.c, start="07:00", end="08:00").status_code, 400)
        self.assertEqual(book(self.c, start="17:30", end="18:30").status_code, 400)
        self.assertEqual(self.c.get("/api/bookings").get_json()["bookings"], [])

    def test_availability(self):
        self.assertEqual(book(self.c, start="09:00", end="10:00", booker="Alice").status_code, 201)
        r = self.c.get("/api/availability?date=" + DATE)
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertEqual(data["date"], DATE)
        roomA = [x for x in data["rooms"] if x["room"] == "Room A"][0]
        slots = {s["start"]: s for s in roomA["slots"]}
        self.assertFalse(slots["09:00"]["free"])
        self.assertEqual(slots["09:00"]["booker"], "Alice")
        self.assertFalse(slots["09:30"]["free"])
        self.assertTrue(slots["10:00"]["free"])
        self.assertTrue(slots["08:00"]["free"])
        roomB = [x for x in data["rooms"] if x["room"] == "Room B"][0]
        self.assertTrue(all(s["free"] for s in roomB["slots"]))

    def test_availability_invalid_date(self):
        self.assertEqual(self.c.get("/api/availability?date=nope").status_code, 400)

    def test_cancel_and_rebook(self):
        r = book(self.c)
        bid = r.get_json()["booking"]["id"]
        cr = self.c.post("/api/bookings/%d/cancel" % bid)
        self.assertEqual(cr.status_code, 200)
        self.assertEqual(self.c.get("/api/bookings").get_json()["bookings"], [])
        self.assertEqual(book(self.c, booker="Bob").status_code, 201)
        self.assertEqual(self.c.post("/api/bookings/999999/cancel").status_code, 404)

    def test_filters(self):
        self.assertEqual(book(self.c, room="Room A", start="09:00", end="10:00").status_code, 201)
        self.assertEqual(book(self.c, room="Room B", start="09:00", end="10:00").status_code, 201)
        self.assertEqual(book(self.c, room="Room A", date="2031-03-11", start="09:00", end="10:00").status_code, 201)
        by_room = self.c.get("/api/bookings?room=Room%20A").get_json()["bookings"]
        self.assertEqual(len(by_room), 2)
        by_date = self.c.get("/api/bookings?date=" + DATE).get_json()["bookings"]
        self.assertEqual(len(by_date), 2)

    def test_form_post_booking(self):
        r = self.c.post("/book", data={"room": "Room C", "date": DATE, "start": "13:00", "end": "14:00", "booker": "Form"})
        self.assertEqual(r.status_code, 201)

    def test_signature_create_app(self):
        sig = inspect.signature(app_module.create_app)
        self.assertEqual(len(sig.parameters), 0)


if __name__ == "__main__":
    unittest.main()
