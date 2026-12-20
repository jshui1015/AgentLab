# Meeting Room Booking

A shared, browser-based meeting room booking system for the whole team. It replaces the shared spreadsheet: everyone sees the same bookings, double bookings are blocked automatically, and cancelled bookings free their slot immediately.

- Backed by a single server-side SQLite database, so all team members see the same data.
- Three sample rooms are seeded on first run: **Room A**, **Room B**, **Room C**.
- Bookings use fixed **30-minute slots** from **08:00 to 18:00**.
- No accounts or login — you just type your name when booking.
- Anyone may cancel a booking after confirming.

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

The top navigation bar has four entries: **Check availability**, **Book a room**, **Bookings**, and **Help**.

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

### 4. Help

Open **Help** (`/help`) for a short in-app guide covering how to check availability, book, and cancel.

## Project layout

- `app.py` — Flask app and routes (`/`, `/book`, `/bookings`, `/bookings/<id>/cancel`, `/help`).
- `models.py` — SQLite data layer: schema, room seeding, overlap-safe booking creation, cancellation.
- `templates/` — HTML pages (`base.html`, `index.html`, `book.html`, `bookings.html`, `help.html`).
- `static/style.css` — responsive styling.
- `test_app.py` — automated tests for the booking rules and pages.

## Notes

- Slots are fixed 30-minute blocks between 08:00 and 18:00.
- Overlap protection uses a serialized SQLite transaction, so concurrent requests cannot create double bookings.
- The database is a single file; back it up by copying that file.
