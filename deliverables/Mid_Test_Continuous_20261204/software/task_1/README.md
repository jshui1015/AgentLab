# Meeting Room Booking

A shared, browser-based meeting room booking system for the whole team. It runs as a small Flask app backed by a server-side SQLite database, so everyone who opens the app sees the same bookings. There are no accounts or logins — a free-text name is enough.

It replaces the shared spreadsheet and fixes its two main problems:

- **No double bookings.** The server rejects any booking that overlaps an existing one for the same room, even when two people submit at the same moment.
- **Cancellations stick.** Cancelling a booking deletes it from the database, so it immediately disappears from availability and the booking list.

## Requirements

- Python 3.13
- Flask (already installed in the provided environment)

## Start the app

From the project directory:

```bash
python app.py
```

Then open <http://127.0.0.1:5000> in a browser.

Optional environment variables:

| Variable | Default | Meaning |
| --- | --- | --- |
| `PORT` | `5000` | Port the server listens on. |
| `AGENTLAB_DATA_DIR` | `./data` | Directory holding the SQLite file `bookings.db`. |

The database file and its tables are created automatically on first start, and the three sample rooms are seeded if they are missing. To start over with an empty database, stop the app and delete the `data/` directory.

## Rooms and slots

Three rooms are seeded automatically:

| Room | Capacity |
| --- | --- |
| Aurora | 8 |
| Birch | 4 |
| Cedar | 12 |

Bookings use 30-minute slots between **08:00 and 20:00**. A booking may span several consecutive slots (for example 09:00–10:30); start and end times must fall on a 30-minute boundary.

## How to use the system

The page itself also contains a **How to use** section.

### 1. Check availability

1. In the **Check availability** section, pick a date.
2. Press **Show availability**.
3. Each room is shown with all of its 30-minute slots for that date:
   - **Green** = free.
   - **Red** = booked, with the booker's name shown.

### 2. Book a room

1. In the **Book a room** section, choose a **room**, a **date**, a **start** time and an **end** time.
2. Type your **name** (free text, up to 80 characters).
3. Press **Book**.

If the slot is free, a green confirmation appears and the availability view and booking list refresh. If the requested time overlaps an existing booking, the server rejects it with a red error such as:

> That slot is already booked (10:00–11:00 by Alice). Please pick another time.

Nothing is saved in that case. Adjacent bookings (for example 09:00–10:00 followed by 10:00–11:00) are allowed.

### 3. Cancel a booking

1. Find the booking in the **Upcoming bookings** table. You can filter by date and/or room and press **Refresh list**.
2. Press **Cancel** on the row.
3. Confirm in the browser dialog that appears.

Anyone may cancel any booking. After confirming, the booking is removed and the availability view updates immediately.

## HTTP API

The UI is built on a small JSON API, which you can also call directly:

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/` | The single-page UI. |
| `GET` | `/api/rooms` | List rooms with capacities. |
| `GET` | `/api/availability?date=YYYY-MM-DD` | Per-room 30-minute slots with free/booked status and booker name. |
| `GET` | `/api/bookings?date=YYYY-MM-DD&room_id=N` | List bookings, optionally filtered by date and/or room. |
| `POST` | `/api/bookings` | Create a booking. JSON body: `room_id`, `date`, `start`, `end`, `booker`. Returns `201` on success, `409` on overlap, `400` on invalid input. |
| `POST` | `/api/bookings/<id>/cancel` | Cancel a booking. Returns `200`, or `404` if it no longer exists. |

Example:

```bash
curl -X POST http://127.0.0.1:5000/api/bookings \
  -H 'Content-Type: application/json' \
  -d '{"room_id": 1, "date": "2030-01-15", "start": "09:00", "end": "10:00", "booker": "Sam"}'
```

## How double bookings are prevented

Each booking insert runs inside a SQLite `BEGIN IMMEDIATE` transaction. Inside that transaction the server checks for any existing booking for the same room and date whose time range overlaps the requested one (`start_min < new_end AND end_min > new_start`). If a clash exists the transaction is rolled back and the request returns `409` with a clear message. Because the write lock is taken before the check, two simultaneous requests for the same slot are serialised: exactly one succeeds and the other is rejected. The database uses WAL mode with a busy timeout so concurrent readers are not blocked.

## Running the tests

The test suite exercises room seeding, availability rendering, successful booking, overlap rejection (with no duplicate record), cancellation, input validation, filtering, and concurrent overlapping requests (exactly one wins). It uses the Flask test client and a temporary database, so it does not touch your real data.

```bash
python test_app.py
```

Expected result: all tests pass (`OK`).

## Project layout

| File | Purpose |
| --- | --- |
| `app.py` | Flask app: database setup and seeding, JSON API, and the single-page UI (inline CSS/JS). |
| `test_app.py` | Automated tests using the Flask test client. |
| `README.md` | This document. |
| `data/bookings.db` | SQLite database, created on first run (not committed). |
