# Meeting Room Booking

A small single-team meeting room booking web app built with Python (Flask + SQLite). It prevents double bookings and keeps records accurate after cancellations.

- Overlapping active bookings for the same room are rejected with HTTP 409.
- Cancelling a booking is a soft cancel: the record stays visible as `cancelled` and no longer blocks the slot.
- Adjacent bookings (e.g. 09:00-10:00 and 10:00-11:00) are both allowed.

## Requirements

- Python 3.13 (or any recent Python 3)
- Flask (see `requirements.txt`)

## Start the app

1. Install dependencies (only needed once):

   ```bash
   pip install -r requirements.txt
   ```

2. Run the server:

   ```bash
   python app.py
   ```

3. Open http://localhost:5000 in your browser.

On first run the app creates `bookings.db` in the project directory and seeds three rooms: `Aurora` (8 seats), `Basalt` (4 seats), `Cobalt` (12 seats). To use a different database file, set the `BOOKINGS_DB` environment variable before starting.

## Using the UI

All actions happen on the single page at http://localhost:5000.

1. **Pick a room** in the *Room* dropdown.
2. **Pick a date** and a **start** and **end** time (24-hour `HH:MM`).
3. Optionally add a *Title* and *Booked by* name.
4. Click **Check availability** to see whether the room is free for that range.
5. Click **Book room** to create the booking. If the slot overlaps an active booking, you get a conflict message and nothing is saved.
6. The *Bookings for selected room* table lists all bookings for the room, with an `active` or `cancelled` badge. Cancelled rows are struck through.
7. Click **Cancel** on an active booking and confirm. The row is marked `cancelled` and the slot becomes bookable again.

## API reference

All endpoints return JSON.

### List rooms

`GET /api/rooms`

Returns `[{"id": 1, "name": "Aurora", "capacity": 8}, ...]`.

### Check availability

`GET /api/availability?room_id=1&date=2026-11-20&start_time=09:00&end_time=10:00`

- Free slot: `{"available": true, ...}`
- Conflict: `{"available": false, "conflict": {...}, "message": "..."}`
- Invalid input: HTTP 400 with `{"error": "..."}`

Overlap is detected with half-open intervals: an existing booking conflicts when `existing.start_time < new.end_time AND existing.end_time > new.start_time`. Cancelled bookings are ignored.

### Create a booking

`POST /api/bookings` with JSON body:

```json
{"room_id": 1, "date": "2026-11-20", "start_time": "09:00", "end_time": "10:00", "title": "Sprint planning", "booked_by": "Alex"}
```

- Success: HTTP 201 with the created booking.
- Missing fields, bad date/time format, `end_time <= start_time`, or a past start time: HTTP 400 with `{"error": "..."}`.
- Overlapping active booking: HTTP 409 with `{"error": "Conflict: ...", "conflict": {...}}`. The check and insert run in one transaction, so two overlapping requests cannot both succeed.

### List bookings

`GET /api/bookings?room_id=1` (optional filters: `room_id`, `date`, `status`)

Returns bookings ordered by date and start time, each with `status` of `active` or `cancelled`.

### Cancel a booking

`POST /api/bookings/<id>/cancel`

Marks the booking `cancelled` and returns the updated record. Cancelling an already-cancelled booking is idempotent and returns the same record. Unknown id returns HTTP 404.

## Example workflow with curl

```bash
# Check availability
curl "http://localhost:5000/api/availability?room_id=1&date=2026-11-20&start_time=09:00&end_time=10:00"

# Book the slot
curl -X POST http://localhost:5000/api/bookings \
  -H "Content-Type: application/json" \
  -d '{"room_id":1,"date":"2026-11-20","start_time":"09:00","end_time":"10:00","title":"Sprint planning"}'

# Cancel booking 1
curl -X POST http://localhost:5000/api/bookings/1/cancel
```

## Notes

- Times are stored as `YYYY-MM-DD` dates and `HH:MM` times; the app compares them as strings, which is safe for this fixed format.
- Bookings must start in the future; past times are rejected.
- To reset all data, stop the server and delete `bookings.db`; it will be recreated with the seed rooms on the next start.
