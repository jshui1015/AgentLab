import os
import sqlite3
import tempfile
import threading

import pytest

# Point the app at a private temporary database BEFORE importing it, because
# importing app.py initializes and seeds the SQLite database. The path is
# captured once and every fixture re-points the app at it, so this suite never
# touches the process-wide configured database and leaves no residue behind.
_TMPDIR = tempfile.TemporaryDirectory()
_DB_PATH = os.path.join(_TMPDIR.name, "test_meeting_rooms.db")
os.environ["MEETING_DB_PATH"] = _DB_PATH

import app as app_module  # noqa: E402

DATE = "2030-01-15"
OTHER_DATE = "2030-01-16"


def _use_private_db():
    """Force the app module to use this suite's private database."""
    os.environ["MEETING_DB_PATH"] = _DB_PATH
    app_module.init_db()


def _reset_db():
    """Recreate a clean, isolated database for each test."""
    _use_private_db()
    conn = sqlite3.connect(_DB_PATH, timeout=30)
    try:
        conn.execute("DELETE FROM bookings")
        conn.commit()
    finally:
        conn.close()


@pytest.fixture()
def client():
    _reset_db()
    application = app_module.create_app()
    application.config.update(TESTING=True)
    with application.test_client() as c:
        yield c
    # Clean up so nothing leaks into a shared database.
    _reset_db()


def book(client, room="Room A", date=DATE, start="09:00", end="10:00", booker="Alice"):
    return client.post(
        "/api/bookings",
        json={"room": room, "date": date, "start": start, "end": end, "booker": booker},
    )


def availability(client, date=DATE):
    resp = client.get("/api/availability?date=" + date)
    assert resp.status_code == 200
    return resp.get_json()


def slot_for(data, room, start):
    for entry in data["rooms"]:
        if entry["room"] == room:
            for slot in entry["slots"]:
                if slot["start"] == start:
                    return slot
    raise AssertionError("slot %s in %s not found" % (start, room))


def test_index_lists_four_rooms(client):
    resp = client.get("/")
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    for name in ["Room A", "Room B", "Room C", "Room D"]:
        assert name in body

    rooms = client.get("/api/rooms").get_json()["rooms"]
    assert [r["name"] for r in rooms] == ["Room A", "Room B", "Room C", "Room D"]


def test_valid_booking_succeeds(client):
    resp = book(client)
    assert resp.status_code == 201, resp.get_data(as_text=True)
    data = resp.get_json()
    assert data["ok"] is True
    booking = data["booking"]
    assert booking["id"]
    assert booking["room"] == "Room A"
    assert booking["date"] == DATE
    assert booking["start"] == "09:00"
    assert booking["end"] == "10:00"
    assert booking["booker"] == "Alice"

    listed = client.get("/api/bookings").get_json()["bookings"]
    assert any(b["id"] == booking["id"] for b in listed)


def test_overlap_rejected(client):
    assert book(client, start="09:00", end="10:00").status_code == 201
    # Exact overlap
    assert book(client, start="09:00", end="10:00", booker="Bob").status_code == 409
    # Partial overlap
    assert book(client, start="09:30", end="10:30", booker="Bob").status_code == 409
    # Enclosing overlap
    assert book(client, start="08:30", end="10:30", booker="Bob").status_code == 409

    listed = client.get("/api/bookings").get_json()["bookings"]
    assert len(listed) == 1


def test_adjacent_and_other_room_allowed(client):
    assert book(client, start="09:00", end="10:00").status_code == 201
    assert book(client, start="10:00", end="11:00", booker="Bob").status_code == 201
    assert book(client, room="Room B", start="09:00", end="10:00", booker="Cara").status_code == 201
    assert book(client, date=OTHER_DATE, start="09:00", end="10:00", booker="Dan").status_code == 201


def test_invalid_inputs_rejected(client):
    # start >= end
    assert book(client, start="10:00", end="10:00").status_code == 400
    assert book(client, start="11:00", end="10:00").status_code == 400
    # not aligned to 30 minutes
    assert book(client, start="09:15", end="10:00").status_code == 400
    assert book(client, start="09:00", end="10:45").status_code == 400
    # invalid date
    assert book(client, date="not-a-date").status_code == 400
    # empty booker name
    assert book(client, booker="").status_code == 400
    assert book(client, booker="   ").status_code == 400
    # unknown room
    assert book(client, room="Room Z").status_code == 400

    listed = client.get("/api/bookings").get_json()["bookings"]
    assert listed == []


def test_concurrent_double_booking_exactly_one_success(client):
    application = app_module.create_app()
    application.config.update(TESTING=True)
    results = []
    lock = threading.Lock()
    barrier = threading.Barrier(2)

    def attempt(name):
        # Each thread creates its own test client.
        with application.test_client() as c:
            barrier.wait()
            resp = book(c, start="14:00", end="15:00", booker=name)
            with lock:
                results.append(resp.status_code)

    threads = [threading.Thread(target=attempt, args=(n,)) for n in ("Thread1", "Thread2")]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)

    assert sorted(results) == [201, 409], results
    listed = client.get("/api/bookings").get_json()["bookings"]
    assert len(listed) == 1


def test_availability_reflects_bookings(client):
    assert book(client, start="09:00", end="10:00", booker="Alice").status_code == 201
    data = availability(client)
    assert data["ok"] is True
    assert data["date"] == DATE

    taken = slot_for(data, "Room A", "09:00")
    assert taken["free"] is False
    assert taken["booker"] == "Alice"
    assert slot_for(data, "Room A", "09:30")["free"] is False

    free = slot_for(data, "Room A", "10:00")
    assert free["free"] is True
    assert slot_for(data, "Room B", "09:00")["free"] is True


def test_cancellation_frees_slot_for_rebooking(client):
    resp = book(client, start="09:00", end="10:00", booker="Alice")
    assert resp.status_code == 201
    booking_id = resp.get_json()["booking"]["id"]

    assert slot_for(availability(client), "Room A", "09:00")["free"] is False

    cancel = client.post("/api/bookings/%d/cancel" % booking_id)
    assert cancel.status_code == 200
    assert cancel.get_json()["ok"] is True

    assert slot_for(availability(client), "Room A", "09:00")["free"] is True
    assert client.get("/api/bookings").get_json()["bookings"] == []

    # Slot can be rebooked after cancellation.
    assert book(client, start="09:00", end="10:00", booker="Bob").status_code == 201


def test_cancel_unknown_booking_returns_404(client):
    assert client.post("/api/bookings/999999/cancel").status_code == 404
