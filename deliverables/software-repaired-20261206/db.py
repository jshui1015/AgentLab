"""SQLite schema, connection helpers, seeding, overlap-safe booking logic,
and dashboard metric computation.

Overlap prevention strategy
---------------------------
A booking spanning N 30-minute slots is expanded into N rows in the
``booking_slots`` table, one per (room_id, slot_date, slot_start).  That
table has a UNIQUE(room_id, slot_date, slot_start) constraint, so the
database itself refuses to store two bookings in the same room at the same
30-minute slot on the same day.  All slot rows for one booking are inserted
inside a single transaction; if any slot is already taken the whole
transaction is rolled back and no partial booking is left behind.

Cancellation
------------
Cancelling a booking does not delete the row.  It sets ``cancelled_at`` and
removes the booking's rows from ``booking_slots`` so the slots become free
again.  Keeping the row lets the dashboard report cancellation counts and
rates.  Active (non-cancelled) bookings are those with ``cancelled_at IS
NULL``.

Dashboard metric conventions
----------------------------
* A booking is attributed to its **start date only** (``booking_date``).
* "Total time reserved" counts only **active** (non-cancelled) bookings.
* Busiest day-of-week and busiest 30-minute time-of-day slots are computed
  from **active** bookings only.
* Cancellation counts/rates include cancelled bookings; the rate is
  ``cancelled / (active + cancelled)`` for the selected range.
"""

import os
import sqlite3
from datetime import date, datetime, time

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

ROOMS = ["Room A", "Room B", "Room C", "Room D"]

SLOT_MINUTES = 30
DAY_START = time(8, 0)
DAY_END = time(18, 0)

MAX_BOOKER_LEN = 80

DEFAULT_DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bookings.db")

WEEKDAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


class BookingError(Exception):
    """Base class for booking problems that should be shown to the user."""


class ValidationError(BookingError):
    """Invalid input (bad date, misaligned times, empty name, ...)."""


class ConflictError(BookingError):
    """The requested slots overlap an existing booking."""


class NotFoundError(BookingError):
    """The referenced booking does not exist."""


# ---------------------------------------------------------------------------
# Connection helpers
# ---------------------------------------------------------------------------

def get_db_path():
    """Return the database path, honouring the BOOKING_DB environment variable."""
    return os.environ.get("BOOKING_DB", DEFAULT_DB_PATH)


def connect(db_path=None):
    """Open a connection with sane defaults (row access by name, FK on)."""
    path = db_path or get_db_path()
    conn = sqlite3.connect(path, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


def init_db(db_path=None):
    """Create tables if needed and idempotently seed the four rooms."""
    conn = connect(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS rooms (
                id   INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE
            );

            CREATE TABLE IF NOT EXISTS bookings (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                room_id     INTEGER NOT NULL REFERENCES rooms(id),
                booker      TEXT NOT NULL,
                booking_date TEXT NOT NULL,
                start_time  TEXT NOT NULL,
                end_time    TEXT NOT NULL,
                created_at  TEXT NOT NULL,
                cancelled_at TEXT
            );

            CREATE TABLE IF NOT EXISTS booking_slots (
                booking_id INTEGER NOT NULL REFERENCES bookings(id) ON DELETE CASCADE,
                room_id    INTEGER NOT NULL REFERENCES rooms(id),
                slot_date  TEXT NOT NULL,
                slot_start TEXT NOT NULL,
                UNIQUE (room_id, slot_date, slot_start)
            );

            CREATE INDEX IF NOT EXISTS idx_slots_booking ON booking_slots(booking_id);
            CREATE INDEX IF NOT EXISTS idx_bookings_date ON bookings(booking_date);
            """
        )
        # Migrate older databases that lack newer columns.
        bcols = {r["name"] for r in conn.execute("PRAGMA table_info(bookings)")}
        if "cancelled_at" not in bcols:
            conn.execute("ALTER TABLE bookings ADD COLUMN cancelled_at TEXT")
        scols = {r["name"] for r in conn.execute("PRAGMA table_info(booking_slots)")}
        if "slot_date" not in scols:
            conn.execute("ALTER TABLE booking_slots ADD COLUMN slot_date TEXT")
            conn.execute(
                """
                UPDATE booking_slots
                SET slot_date = (SELECT booking_date FROM bookings WHERE bookings.id = booking_slots.booking_id)
                WHERE slot_date IS NULL
                """
            )

        conn.execute("BEGIN IMMEDIATE")
        try:
            for name in ROOMS:
                conn.execute("INSERT OR IGNORE INTO rooms (name) VALUES (?)", (name,))
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------

def _parse_date(value):
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    try:
        return datetime.strptime(str(value).strip(), "%Y-%m-%d").date()
    except (ValueError, TypeError):
        raise ValidationError("Date must be in YYYY-MM-DD format.")


def _parse_time(value):
    if isinstance(value, time):
        return value
    try:
        return datetime.strptime(str(value).strip(), "%H:%M").time()
    except (ValueError, TypeError):
        raise ValidationError("Time must be in HH:MM format.")


def _minutes(t):
    return t.hour * 60 + t.minute


def _validate_booking(room_id, booker, booking_date, start_time, end_time):
    """Validate and normalise a booking request; return (room_id, booker, date, start, end, slots)."""
    if booker is None or not str(booker).strip():
        raise ValidationError("Booker name is required.")
    booker = str(booker).strip()
    if len(booker) > MAX_BOOKER_LEN:
        raise ValidationError("Booker name must be at most %d characters." % MAX_BOOKER_LEN)

    if room_id is None:
        raise ValidationError("Room is required.")
    try:
        room_id = int(room_id)
    except (TypeError, ValueError):
        raise ValidationError("Room is invalid.")

    d = _parse_date(booking_date)
    start = _parse_time(start_time)
    end = _parse_time(end_time)

    day_start = _minutes(DAY_START)
    day_end = _minutes(DAY_END)
    s, e = _minutes(start), _minutes(end)

    if s % SLOT_MINUTES or e % SLOT_MINUTES:
        raise ValidationError("Times must align to 30-minute boundaries.")
    if e <= s:
        raise ValidationError("End time must be after start time.")
    if s < day_start or e > day_end:
        raise ValidationError("Bookings must be within working hours 08:00-18:00.")

    slots = []
    cur = s
    while cur < e:
        slots.append("%02d:%02d" % (cur // 60, cur % 60))
        cur += SLOT_MINUTES

    return room_id, booker, d, start, end, slots


# ---------------------------------------------------------------------------
# Queries
# ---------------------------------------------------------------------------

def list_rooms(db_path=None):
    conn = connect(db_path)
    try:
        return [dict(r) for r in conn.execute("SELECT id, name FROM rooms ORDER BY id")]
    finally:
        conn.close()


def get_room(room_id, db_path=None):
    conn = connect(db_path)
    try:
        row = conn.execute("SELECT id, name FROM rooms WHERE id = ?", (room_id,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def day_slots():
    """Return the list of 30-minute slot start labels for a working day."""
    slots = []
    cur = _minutes(DAY_START)
    end = _minutes(DAY_END)
    while cur < end:
        slots.append("%02d:%02d" % (cur // 60, cur % 60))
        cur += SLOT_MINUTES
    return slots


def get_bookings_for_date(booking_date, db_path=None):
    """Return active (non-cancelled) bookings for a date."""
    d = _parse_date(booking_date)
    conn = connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT b.id, b.room_id, r.name AS room_name, b.booker,
                   b.booking_date, b.start_time, b.end_time
            FROM bookings b JOIN rooms r ON r.id = b.room_id
            WHERE b.booking_date = ? AND b.cancelled_at IS NULL
            ORDER BY b.start_time, r.id
            """,
            (d.isoformat(),),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_availability(booking_date, db_path=None):
    """Return {room_name: {slot: booker_or_None}} for the given date."""
    d = _parse_date(booking_date)
    rooms = list_rooms(db_path)
    slots = day_slots()
    grid = {room["name"]: {slot: None for slot in slots} for room in rooms}

    conn = connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT r.name AS room_name, s.slot_start, b.booker
            FROM booking_slots s
            JOIN rooms r ON r.id = s.room_id
            JOIN bookings b ON b.id = s.booking_id
            WHERE s.slot_date = ?
            """,
            (d.isoformat(),),
        ).fetchall()
        for row in rows:
            if row["room_name"] in grid and row["slot_start"] in grid[row["room_name"]]:
                grid[row["room_name"]][row["slot_start"]] = row["booker"]
    finally:
        conn.close()
    return grid


# ---------------------------------------------------------------------------
# Mutations
# ---------------------------------------------------------------------------

def create_booking(room_id, booker, booking_date, start_time, end_time, db_path=None):
    """Create a booking atomically; raise ConflictError on overlap.

    Returns the new booking id.
    """
    room_id, booker, d, start, end, slots = _validate_booking(
        room_id, booker, booking_date, start_time, end_time
    )

    conn = connect(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            room = conn.execute("SELECT id FROM rooms WHERE id = ?", (room_id,)).fetchone()
            if room is None:
                raise ValidationError("Unknown room.")

            cur = conn.execute(
                """
                INSERT INTO bookings (room_id, booker, booking_date, start_time, end_time, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    room_id,
                    booker,
                    d.isoformat(),
                    start.strftime("%H:%M"),
                    end.strftime("%H:%M"),
                    datetime.utcnow().isoformat(timespec="seconds"),
                ),
            )
            booking_id = cur.lastrowid

            for slot in slots:
                conn.execute(
                    "INSERT INTO booking_slots (booking_id, room_id, slot_date, slot_start) VALUES (?, ?, ?, ?)",
                    (booking_id, room_id, d.isoformat(), slot),
                )

            conn.execute("COMMIT")
            return booking_id
        except sqlite3.IntegrityError:
            conn.execute("ROLLBACK")
            raise ConflictError(
                "That room is already booked for one or more of the requested slots."
            )
        except Exception:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()


def cancel_booking(booking_id, db_path=None):
    """Mark a booking cancelled and free its slots; raise NotFoundError if missing."""
    try:
        booking_id = int(booking_id)
    except (TypeError, ValueError):
        raise NotFoundError("Booking not found.")

    conn = connect(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = conn.execute(
                "SELECT id, cancelled_at FROM bookings WHERE id = ?", (booking_id,)
            ).fetchone()
            if row is None:
                raise NotFoundError("Booking not found.")
            if row["cancelled_at"] is None:
                conn.execute(
                    "UPDATE bookings SET cancelled_at = ? WHERE id = ?",
                    (datetime.utcnow().isoformat(timespec="seconds"), booking_id),
                )
            conn.execute("DELETE FROM booking_slots WHERE booking_id = ?", (booking_id,))
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()


def get_booking(booking_id, db_path=None):
    conn = connect(db_path)
    try:
        row = conn.execute(
            """
            SELECT b.id, b.room_id, r.name AS room_name, b.booker,
                   b.booking_date, b.start_time, b.end_time, b.cancelled_at
            FROM bookings b JOIN rooms r ON r.id = b.room_id
            WHERE b.id = ?
            """,
            (booking_id,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Dashboard metrics
# ---------------------------------------------------------------------------

def _duration_minutes(start_time, end_time):
    s = _parse_time(start_time)
    e = _parse_time(end_time)
    return _minutes(e) - _minutes(s)


def compute_dashboard_metrics(start_date, end_date, room_id=None, db_path=None):
    """Compute dashboard metrics for an inclusive date range.

    ``start_date``/``end_date`` are ``YYYY-MM-DD`` strings (already validated
    and ordered by the caller).  ``room_id`` optionally restricts to one room.

    Returns a dict with per-room rows, busiest day-of-week, busiest 30-minute
    slots, cancellation metrics and an interpretation summary.
    """
    start = _parse_date(start_date)
    end = _parse_date(end_date)
    if end < start:
        start, end = end, start

    rooms = list_rooms(db_path)
    if room_id is not None:
        try:
            room_id = int(room_id)
        except (TypeError, ValueError):
            room_id = None
    selected_rooms = [r for r in rooms if room_id is None or r["id"] == room_id]

    conn = connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT b.id, b.room_id, r.name AS room_name, b.booking_date,
                   b.start_time, b.end_time, b.cancelled_at
            FROM bookings b JOIN rooms r ON r.id = b.room_id
            WHERE b.booking_date >= ? AND b.booking_date <= ?
            """,
            (start.isoformat(), end.isoformat()),
        ).fetchall()
    finally:
        conn.close()

    allowed_ids = {r["id"] for r in selected_rooms}

    per_room = {
        r["id"]: {
            "room_id": r["id"],
            "room_name": r["name"],
            "booking_count": 0,
            "active_count": 0,
            "cancelled_count": 0,
            "reserved_minutes": 0,
            "cancellation_rate": 0.0,
        }
        for r in selected_rooms
    }

    weekday_counts = {name: 0 for name in WEEKDAY_NAMES}
    slot_counts = {slot: 0 for slot in day_slots()}

    total_active = 0
    total_cancelled = 0

    for row in rows:
        rid = row["room_id"]
        if rid not in allowed_ids:
            continue
        bucket = per_room[rid]
        bucket["booking_count"] += 1
        if row["cancelled_at"] is not None:
            bucket["cancelled_count"] += 1
            total_cancelled += 1
            continue
        # Active booking: contributes to time and usage metrics.
        bucket["active_count"] += 1
        total_active += 1
        bucket["reserved_minutes"] += _duration_minutes(row["start_time"], row["end_time"])

        d = _parse_date(row["booking_date"])
        weekday_counts[WEEKDAY_NAMES[d.weekday()]] += 1

        s = _minutes(_parse_time(row["start_time"]))
        e = _minutes(_parse_time(row["end_time"]))
        cur = s
        while cur < e:
            label = "%02d:%02d" % (cur // 60, cur % 60)
            if label in slot_counts:
                slot_counts[label] += 1
            cur += SLOT_MINUTES

    room_rows = []
    for r in selected_rooms:
        bucket = per_room[r["id"]]
        total = bucket["active_count"] + bucket["cancelled_count"]
        bucket["cancellation_rate"] = (bucket["cancelled_count"] / total) if total else 0.0
        bucket["reserved_hours"] = round(bucket["reserved_minutes"] / 60.0, 2)
        room_rows.append(bucket)

    total_bookings = total_active + total_cancelled
    overall_cancellation_rate = (total_cancelled / total_bookings) if total_bookings else 0.0

    busiest_days = sorted(
        ({"day": k, "count": v} for k, v in weekday_counts.items()),
        key=lambda x: (-x["count"], WEEKDAY_NAMES.index(x["day"])),
    )
    busiest_slots = sorted(
        ({"slot": k, "count": v} for k, v in slot_counts.items()),
        key=lambda x: (-x["count"], x["slot"]),
    )

    summary = _build_summary(room_rows, busiest_days, busiest_slots, total_active)

    return {
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "room_filter": room_id,
        "rooms": room_rows,
        "busiest_days": busiest_days,
        "busiest_slots": busiest_slots,
        "total_active": total_active,
        "total_cancelled": total_cancelled,
        "total_bookings": total_bookings,
        "overall_cancellation_rate": overall_cancellation_rate,
        "summary": summary,
        "is_empty": total_bookings == 0,
    }


def _build_summary(room_rows, busiest_days, busiest_slots, total_active):
    """Build a short interpretation block for the manager."""
    summary = {
        "most_used_room": None,
        "least_used_room": None,
        "peak_day": None,
        "peak_slot": None,
        "message": "",
    }
    if total_active == 0:
        summary["message"] = (
            "No active bookings in the selected range, so there is no usage to compare."
        )
        return summary

    used = [r for r in room_rows if r["active_count"] > 0]
    if used:
        most = max(used, key=lambda r: (r["reserved_minutes"], r["active_count"]))
        least = min(used, key=lambda r: (r["reserved_minutes"], r["active_count"]))
        summary["most_used_room"] = most["room_name"]
        summary["least_used_room"] = least["room_name"]

    peak_day = busiest_days[0] if busiest_days and busiest_days[0]["count"] > 0 else None
    peak_slot = busiest_slots[0] if busiest_slots and busiest_slots[0]["count"] > 0 else None
    if peak_day:
        summary["peak_day"] = peak_day["day"]
    if peak_slot:
        summary["peak_slot"] = peak_slot["slot"]

    parts = []
    if summary["most_used_room"]:
        parts.append("Most used room: %s." % summary["most_used_room"])
    if summary["least_used_room"]:
        parts.append("Least used room: %s." % summary["least_used_room"])
    if summary["peak_day"]:
        parts.append("Busiest day: %s." % summary["peak_day"])
    if summary["peak_slot"]:
        parts.append("Busiest slot: %s." % summary["peak_slot"])
    summary["message"] = " ".join(parts)
    return summary
