# Meeting Room Booking

A shared server-side web app for booking four meeting rooms (Room A, Room B, Room C, Room D) in 30-minute slots. All bookings live in one central SQLite database on the server, so everyone on the team sees the same data. No login is required — you just enter your name when booking. The server enforces conflict prevention, so double bookings cannot happen, even when two people submit at the same moment.

## Requirements

- Python 3.10+ (developed and tested on Python 3.13)
- Flask (`pip install flask`)
- pytest, only for running the verification tests (`pip install pytest`)

## Setup

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install flask
```

## Run the app

```bash
python app.py
```

Then open <http://127.0.0.1:5000> in a browser. To share it with the team, run it on a server and have everyone open `http://<server-host>:5000`.

- The port defaults to `5000`. Override it with the `PORT` environment variable, e.g. `PORT=8080 python app.py`.
- On first run the app automatically creates and seeds the SQLite database (`meeting_rooms.db` next to `app.py`) with the four rooms. Existing data is kept on later runs.
- To use a different database file, set `MEETING_DB_PATH`, e.g. `MEETING_DB_PATH=/var/data/rooms.db python app.py`.

## How to use it

The page has four sections: **Check availability**, **Book a room**, **Upcoming bookings**, and **How to use this app** (an in-app help section).

### Check availability

1. In **Check availability**, pick a date and press **Show availability**.
2. A grid appears with one row per room and one column per 30-minute slot (08:00–18:00).
3. Green slots are free; red slots show the name of the person who booked them.
4. Click a free slot to prefill the booking form with that room, date, and time.

### Book a room

1. In **Book a room**, choose a room, a date, a start time, and an end time. Times must be on 30-minute boundaries and start must be before end.
2. Enter your name in **Booker name**.
3. Press **Book room**. A confirmation message appears and the availability grid and bookings list refresh.
4. If the slot overlaps an existing booking for the same room and date, the server rejects it with a clear error (e.g. “That time slot is already booked for Room A on 2030-01-15.”). Invalid input (start ≥ end, times not on 30-minute boundaries, invalid date, empty name) is also rejected with an explanatory message.

### Cancel a booking

1. Find the booking in **Upcoming bookings** (optionally filter by date and/or room, then press **Filter**).
2. Press **Cancel** and confirm. The booking is removed immediately, the slot shows as free again, and it can be rebooked right away.

## API reference

The UI uses these JSON endpoints, which you can also call directly:

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/rooms` | List the four rooms. |
| GET | `/api/availability?date=YYYY-MM-DD` | Per-room 30-minute slots for a date, with `free` flag and `booker` for taken slots. |
| GET | `/api/bookings?date=YYYY-MM-DD&room=Room%20A` | List active bookings (filters optional). |
| POST | `/api/bookings` | Create a booking. JSON body: `{"room": "Room A", "date": "2030-01-15", "start": "09:00", "end": "10:00", "booker": "Alice"}`. Returns `201` on success, `400` for invalid input, `409` for a conflict. |
| POST | `/api/bookings/<id>/cancel` | Cancel a booking. Returns `200` on success, `404` if not found. |

## Verification tests

The independent pytest suite in `test_app.py` exercises the HTTP endpoints: valid bookings, overlap rejection, invalid slot times and empty names, concurrent double-booking attempts (exactly one succeeds), availability reflecting bookings, and cancellation freeing the slot for rebooking. It uses its own private temporary database and cleans up after each test, so it never touches your real data.

```bash
pytest -q test_app.py
```
