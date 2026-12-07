# Meeting Room Booking with Manager Dashboard

A shared, browser-based meeting room booking system for the whole team, plus an
interactive **manager dashboard** for reviewing room usage. It runs as a small
Flask app backed by a server-side SQLite database, so everyone who opens the app
sees the same bookings. There are no accounts or logins — a free-text name is
enough.

It replaces the shared spreadsheet and fixes its two main problems:

- **No double bookings.** The server rejects any booking that overlaps an existing one for the same room, even when two people submit at the same moment.
- **Cancellations stick.** Cancelling a booking removes it from availability and the booking list, and records it in a cancellation log so the dashboard can report cancellation rates.

## Requirements

- Python 3.13
- Flask (already installed in the provided environment)
- pytest or `unittest` for the tests (the test files use `unittest`, runnable with `python <file>`)

## Start the app

From the project directory:

```bash
python app.py
```

Then open <http://127.0.0.1:5000> in a browser. The manager dashboard is at
<http://127.0.0.1:5000/dashboard>.

Optional environment variables:

| Variable | Default | Meaning |
| --- | --- | --- |
| `PORT` | `5000` | Port the server listens on. |
| `AGENTLAB_DATA_DIR` | `./data` | Directory holding the SQLite file `bookings.db`. |

The database file and its tables are created automatically on first start, and
the three sample rooms are seeded if they are missing. To start over with an
empty database, stop the app and delete the `data/` directory.

## Rooms and slots

Three rooms are seeded automatically:

| Room | Capacity |
| --- | --- |
| Aurora | 8 |
| Birch | 4 |
| Cedar | 12 |

Bookings use 30-minute slots between **08:00 and 20:00**. A booking may span
several consecutive slots (for example 09:00–10:30); start and end times must
fall on a 30-minute boundary.

## How to use the booking page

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

If the slot is free, a green confirmation appears and the availability view and
booking list refresh. If the requested time overlaps an existing booking, the
server rejects it with a red error such as:

> That slot is already booked (10:00–11:00 by Alice). Please pick another time.

Nothing is saved in that case. Adjacent bookings (for example 09:00–10:00
followed by 10:00–11:00) are allowed.

### 3. Cancel a booking

1. Find the booking in the **Upcoming bookings** table. You can filter by date and/or room and press **Refresh list**.
2. Press **Cancel** on the row.
3. Confirm in the browser dialog that appears.

Anyone may cancel any booking. After confirming, the booking is removed and the
availability view updates immediately. The cancellation is also logged so the
dashboard can count it.

## Manager dashboard

Open **`/dashboard`** (linked from the booking page) to review how the rooms are
being used. The dashboard is rendered by Flask as a single HTML page with inline
CSS and inline SVG charts — no external CDN or JavaScript library is required.

### Selecting a date range

The dashboard has **Start date** and **End date** inputs and an **Update
dashboard** button. The range is passed to the page as query parameters:

| Parameter | Meaning |
| --- | --- |
| `start` | First day of the range, `YYYY-MM-DD`. |
| `end` | Last day of the range, `YYYY-MM-DD`. |

Example: `/dashboard?start=2030-01-01&end=2030-01-31`.

**Date-range convention:** the range is **inclusive of both the start and end
dates**, and bookings are counted by their **booking date** (the `date` column).
For example, `start=2030-01-01&end=2030-01-31` includes bookings dated
2030-01-01 and 2030-01-31, as well as every day in between. A single-day range
uses the same date for `start` and `end`. This convention is also stated on the
dashboard page itself.

**Default range:** if no `start`/`end` parameters are supplied, the dashboard
shows the **last 30 days ending today** (today minus 29 days through today,
inclusive).

Invalid input is handled gracefully: a missing parameter, a malformed date, or a
start date after the end date shows a clear error message and falls back to the
default range. A range with no bookings and no cancellations shows a clear
"No bookings or cancellations were found…" message instead of empty charts.

### What the dashboard shows

For the selected range the dashboard displays:

1. **Per-room booking count and total reserved time (hours)** — a table with each room's capacity, number of bookings, reserved hours, cancellations and cancellation rate, plus bar charts of bookings per room and reserved hours per room.
2. **Busiest days of week and busiest hours of day** — based on booking start times: a bar chart of bookings by day of week (from the booking date) and a bar chart of bookings by hour of day (from the booking start time), with the busiest day and busiest hour highlighted in summary cards.
3. **Cancellation counts and cancellation rate per room and overall** — cancellations are counted from the cancellation log for bookings dated inside the range; the rate is cancellations divided by (remaining bookings + cancellations) for that room, and the same calculation is applied overall.
4. **Textual summaries** highlighting heavily used and underused rooms, including a note when a room had no bookings at all, so the manager can decide whether to change room allocation.

## HTTP API

The UI is built on a small JSON API, which you can also call directly:

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/` | The single-page booking UI. |
| `GET` | `/dashboard?start=YYYY-MM-DD&end=YYYY-MM-DD` | Manager dashboard (HTML). Range inclusive of both dates; defaults to the last 30 days ending today. |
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

Each booking insert runs inside a SQLite `BEGIN IMMEDIATE` transaction. Inside
that transaction the server checks for any existing booking for the same room
and date whose time range overlaps the requested one (`start_min < new_end AND
end_min > new_start`). If a clash exists the transaction is rolled back and the
request returns `409` with a clear message. Because the write lock is taken
before the check, two simultaneous requests for the same slot are serialised:
exactly one succeeds and the other is rejected. The database uses WAL mode with a
busy timeout so concurrent readers are not blocked.

## Running the tests

The tests use the Flask test client and a temporary database, so they do not
touch your real data.

- `test_app.py` covers the original booking functionality: room seeding, availability rendering, successful booking, overlap rejection (with no duplicate record), cancellation, input validation, filtering, and concurrent overlapping requests (exactly one wins).
- `test_dashboard.py` covers the dashboard: the `/dashboard` route rendering (including inline SVG charts and the inclusive-range note), aggregation correctness (per-room counts and durations, cancellation counts and rates, busiest day and hour), inclusive date-range filtering, the default last-30-days range, empty-range messaging, and invalid/reversed date handling.

```bash
python test_app.py
python test_dashboard.py
```

Expected result: all tests pass (`OK`).

## Project layout

| File | Purpose |
| --- | --- |
| `app.py` | Flask app: database setup and seeding, JSON API, the single-page booking UI, and the manager dashboard (inline CSS/JS/SVG). |
| `test_app.py` | Automated tests for the booking functionality. |
| `test_dashboard.py` | Automated tests for the manager dashboard. |
| `README.md` | This document. |
| `data/bookings.db` | SQLite database, created on first run (not committed). |
