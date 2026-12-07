# Meeting Room Booking System

A shared Flask + SQLite web application for booking four meeting rooms. It keeps
the original booking workflow (four rooms, ~20 users, 30-minute slots, booker
name only, no login, server-enforced conflict prevention, one central SQLite
database) and adds an interactive **manager dashboard** for analysing room usage
over a date range.

## Contents

- [Features](#features)
- [Project layout](#project-layout)
- [Running the app](#running-the-app)
- [Booking pages](#booking-pages)
- [Manager dashboard](#manager-dashboard)
- [Metric conventions](#metric-conventions)
- [Running the tests](#running-the-tests)

## Features

- Four rooms: **Room A**, **Room B**, **Room C**, **Room D**.
- Working hours 08:00-18:00 in 30-minute slots.
- Bookings are identified by booker name only (no accounts, no login).
- Conflict prevention is enforced by the server: a booking spanning N slots is
  expanded into N rows in `booking_slots`, which has a
  `UNIQUE(room_id, slot_date, slot_start)` constraint. Overlapping requests are
  rejected atomically (HTTP 409) and no partial booking is stored.
- Cancelling a booking keeps the record (for reporting) but frees its slots.
- A manager dashboard at `/dashboard` with charts, tables and a summary block.

## Project layout

```
app.py                  Flask app factory and routes
 db.py                   SQLite schema, booking logic, dashboard metrics
templates/index.html    Availability + booking page
templates/dashboard.html Manager dashboard page
static/style.css        Shared stylesheet
static/dashboard.js     Client-side chart rendering for the dashboard
test_app.py             pytest suite (booking behaviour + dashboard)
README.md               This file
```

## Running the app

Requirements: Python 3.13 with Flask installed (already available in the
provided environment).

```bash
python app.py
```

The app listens on `http://0.0.0.0:5000` by default. Set `PORT` to change the
port and `BOOKING_DB` to point at a different SQLite file:

```bash
PORT=8000 BOOKING_DB=/tmp/bookings.db python app.py
```

The database schema is created and the four rooms are seeded automatically on
startup, so no manual setup is required.

## Booking pages

- `GET /` - availability grid for a date (default today) plus the booking form.
- `POST /book` - create a booking (room, date, start, end, booker name).
- `POST /bookings/<id>/cancel` - cancel a booking and free its slots.

The main page links to the dashboard via the **Manager dashboard →** link in the
header.

## Manager dashboard

Open `/dashboard` (or click the link on the main page). The dashboard is rendered
from `templates/dashboard.html`; its charts are drawn by `static/dashboard.js`
using plain browser JavaScript and inline CSS - no external CDN or library is
required.

### Filters

- **Start date** and **End date** inputs (`start` and `end` query parameters,
  `YYYY-MM-DD`).
- **Room** selector (`room` query parameter; empty means all rooms).
- Submitted with a normal `GET` form, so the URL is shareable, e.g.
  `/dashboard?start=2030-02-01&end=2030-02-28&room=2`.

### Default range

When no dates are supplied, the dashboard shows the **last 30 days including
today** (today minus 29 days through today). This default is documented in the
UI hint on the dashboard page and here.

### Invalid or reversed dates

- An unparseable date falls back to the default range and shows a notice.
- If the start date is after the end date, the two are swapped and a notice
  explains that the range was swapped.
- An unknown room id is treated as "all rooms".

### What the dashboard shows

- **Summary block**: most used room, least used room, busiest day of week,
  busiest 30-minute slot, and the overall cancellation rate.
- **Usage per room**: a table with bookings, active bookings, cancelled
  bookings, reserved minutes, reserved hours and cancellation rate per room,
  plus bar charts of bookings per room and reserved hours per room.
- **Busiest days and times**: bar charts and tables of active bookings by day of
  week and by 30-minute time-of-day slot.
- **Zero state**: if the selected range (and room filter) contains no bookings,
  a clear "No bookings in this range" message is shown instead of charts, and
  no division by zero occurs.

## Metric conventions

All metrics are computed server-side in `db.compute_dashboard_metrics` from the
booking records in SQLite. The conventions are:

1. **Start-date attribution.** A booking is attributed to its **start date
   only** (`booking_date`). A booking that spans multiple days is counted once,
   on the day it starts, and never on later days.
2. **Active-only time and usage.** "Total time reserved" (minutes/hours) and the
   busiest day-of-week / busiest time-slot metrics count **active
   (non-cancelled)** bookings only. Cancelled bookings contribute no reserved
   time and no usage.
3. **Cancellation metrics.** Booking counts include both active and cancelled
   bookings. The cancellation rate per room is
   `cancelled / (active + cancelled)` for that room in the range; the overall
   rate is `total cancelled / total bookings`. Both are `0.0` when there are no
   bookings, avoiding division by zero.
4. **Busiest slot granularity.** Time-of-day usage is counted per 30-minute
   slot: a booking from 09:00 to 10:30 increments the 09:00, 09:30 and 10:00
   slots.
5. **Filters apply consistently.** The date range and room filter restrict every
   metric (per-room counts, reserved time, busiest days/slots, cancellation
   counts and rates) in the same way.

## Running the tests

The automated tests use `pytest` and run against isolated temporary SQLite
databases, so the real `bookings.db` is never modified.

```bash
pytest -q
```

or, to run the single test file explicitly:

```bash
pytest test_app.py -q
```

The suite covers the existing booking behaviour (seeding, booking, overlap
rejection, cancellation, concurrency, persistence) and the dashboard: metric
computation (per-room counts and time, cancellation rates, busiest day and slot,
start-date attribution, room filter, empty range) and dashboard route responses
(rendering, default range, invalid and reversed dates, zero state, room filter,
static asset loading).
