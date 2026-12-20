# Meeting Room Booking

A shared, browser-based meeting room booking system for the whole team. It replaces the shared spreadsheet: everyone sees the same bookings, double bookings are blocked automatically, and cancelled bookings free their slot immediately.

- Backed by a single server-side SQLite database, so all team members see the same data.
- Three sample rooms are seeded on first run: **Room A**, **Room B**, **Room C**.
- Bookings use fixed **30-minute slots** from **08:00 to 18:00**.
- No accounts or login — you just type your name when booking.
- Anyone may cancel a booking after confirming.
- A **Manager Dashboard** (`/dashboard`) summarises room usage, reserved time, busiest days/hours and cancellations for a chosen date range.

## Requirements

- Python 3.10 or newer (developed and tested on Python 3.13)
- Flask (the only runtime dependency)

## Setup

1. Create and activate a virtual environment (recommended):

   ```bash
   python -m venv .venv
   source .venv/bin/activate    # Windows: .venv\Scripts\activate
   ```

2. Install Flask:

   ```bash
   pip install flask
   ```

## Run the app

From the project folder:

```bash
python app.py
```

Then open <http://127.0.0.1:5000/> in your browser.

- The server listens on `0.0.0.0` and port `5000` by default. Set the `PORT` environment variable to change the port, e.g. `PORT=8000 python app.py`.
- The SQLite database file is created automatically on first run (seeded with Room A, Room B and Room C). By default it is `bookings.sqlite3` next to `app.py`; set `AGENTLAB_DATA_DIR` to store it in a specific directory instead.
- To share the app with the team, run it on one shared server and have everyone open that server's address in their browser. All users then read and write the same database.

## How to use it

The top navigation bar has five entries: **Check availability**, **Book a room**, **Bookings**, **Manager Dashboard**, and **Help**.

### 1. Check availability

Open **Check availability** (home page, `/`).

1. Pick a date with the date field (defaults to today).
2. Press **Show availability**.
3. Each room (Room A, Room B, Room C) is shown as a card listing its 30-minute slots from 08:00 to 18:00. Slots marked **Free** can be booked; slots marked **Booked** show who booked them.

The view always reflects the current database state, so it updates as soon as someone books or cancels.

### 2. Book a room

Open **Book a room** (`/book`).

1. Choose the **Room**, the **Date**, the **Start time** and the **End time** (30-minute slots, end must be after start).
2. Enter **Your name** (required — no login needed).
3. Press **Confirm booking**.

On success you are taken to the **Bookings** page with a confirmation message. If something is wrong you get a clear error message and the form keeps your input:

- End time must be after start time.
- The date must be valid.
- Your name is required.
- If the chosen slot overlaps an existing booking for the same room and date, the booking is rejected with a friendly message asking you to pick another slot. This also holds when several people submit at the same moment — only one booking is stored.

### 3. Cancel a booking

Open **Bookings** (`/bookings`).

1. Optionally filter by **Date** and/or **Room**, then press **Filter** (use **Clear** to reset).
2. Find the booking and press **Cancel**.
3. A confirmation page shows the room, date, time and booker. Press **Yes, cancel this booking** to confirm, or **Keep booking** to go back.

After confirming, the booking is removed and its slot becomes free again. Anyone may cancel any booking.

### 4. Manager Dashboard

Open **Manager Dashboard** (`/dashboard`) from the top navigation (it is also linked from the home page and the Help page). It is meant for the person who manages the rooms and wants to see how they are actually used.

1. Set **Start date** and **End date** with the date fields.
2. Press **Apply range**.

If you open the dashboard without choosing dates, it defaults to the **last 30 days** (today and the 29 days before it).

#### Date-range convention

The range is **inclusive of both the start and end dates**, and it is based on the **booking date** (the date the room is booked for, not the date the booking was created). A booking is counted when `start date <= booking date <= end date`. For example, `start=2030-01-01&end=2030-01-31` includes bookings on 2030-01-01 and on 2030-01-31, and a single-day range (`start == end`) includes that one day.

If a date is not a valid `YYYY-MM-DD` value, or the start date is after the end date, the dashboard shows a clear message and falls back to the default last-30-days range instead of failing. If the range contains no bookings and no cancellations, the dashboard shows a zero-state message.

#### What the dashboard shows

- **Summary cards**: Total bookings, Total reserved time (minutes and hours), Cancellations, Cancellation rate, plus the most used room, least used room, busiest day of week and busiest hour.
- **Charts** (CSS bars, no external CDN needed): bookings per room, total reserved time per room, busiest days of week, busiest hours, and a per-room detail table with bookings, reserved minutes and cancellations.

#### Metric definitions

All metrics are computed from the system's own booking records for the selected range:

- **Booking count (per room and total)**: the number of *active* bookings (rows currently in the `bookings` table) whose booking date falls in the range. Cancelled bookings are not counted as active bookings.
- **Total reserved time**: the sum of the durations of the active bookings in the range. Each booking's duration is `(end slot - start slot) * 30` minutes, so a booking from 09:00 to 10:30 counts as 90 minutes. The dashboard shows the total in minutes and in hours (minutes / 60, rounded to one decimal).
- **Busiest day of week**: the day of the week (Monday–Sunday) on which the most active bookings in the range start, based on each booking's date. Ties go to the earlier day of the week.
- **Busiest hour**: the start hour (08:00–17:00) in which the most active bookings in the range begin, based on each booking's start slot. Ties go to the earlier hour.
- **Cancellations (per room and total)**: the number of cancelled bookings whose booking date falls in the range. Cancelling a booking moves it from `bookings` to the `cancellations` log, and the dashboard reads that log.
- **Cancellation rate**: `cancelled bookings / total bookings in range * 100`, where *total bookings* means active bookings plus cancelled bookings in the range (i.e. every booking that was made for a date in the range, whether or not it was later cancelled). It is shown as a percentage with one decimal place, and is 0% when the range has no bookings at all.
- **Most used / least used room**: the room with the highest / lowest active booking count in the range (ties go to the room listed first).

Because the dashboard reads the same database as the rest of the app, its numbers always reflect the current bookings and cancellations.

### 5. Help

Open **Help** (`/help`) for a short in-app guide covering how to check availability, book, cancel, and read the Manager Dashboard.

## Project layout

- `app.py` — Flask app and routes (`/`, `/book`, `/bookings`, `/bookings/<id>/cancel`, `/dashboard`, `/help`).
- `models.py` — SQLite data layer: schema, room seeding, overlap-safe booking creation, cancellation, and dashboard metric queries.
- `templates/` — HTML pages (`base.html`, `index.html`, `book.html`, `bookings.html`, `dashboard.html`, `help.html`).
- `static/style.css` — responsive styling, including the dashboard cards and bar charts.
- `test_app.py` — automated tests for the booking rules, pages and dashboard metrics.

## Notes

- Slots are fixed 30-minute blocks between 08:00 and 18:00.
- Overlap protection uses a serialized SQLite transaction, so concurrent requests cannot create double bookings.
- The database is a single file; back it up by copying that file.
