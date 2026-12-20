"""Data layer for the meeting room booking system (SQLite)."""

import os
import sqlite3
from contextlib import contextmanager

ROOMS = ["Room A", "Room B", "Room C"]

# 30-minute slots from 08:00 to 18:00 (start slots 0..19, end slots 1..20)
SLOT_COUNT = 20
DAY_START_MINUTES = 8 * 60
SLOT_MINUTES = 30


def slot_label(index):
    """Return 'HH:MM' for a slot index (0 -> 08:00)."""
    minutes = DAY_START_MINUTES + index * SLOT_MINUTES
    return "%02d:%02d" % (minutes // 60, minutes % 60)


SLOT_LABELS = [slot_label(i) for i in range(SLOT_COUNT + 1)]


def db_path():
    data_dir = os.environ.get("AGENTLAB_DATA_DIR")
    if data_dir:
        os.makedirs(data_dir, exist_ok=True)
        return os.path.join(data_dir, "bookings.sqlite3")
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "bookings.sqlite3")


def connect(path=None):
    conn = sqlite3.connect(path or db_path(), timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def transaction(path=None):
    """Serialized write transaction (BEGIN IMMEDIATE) for overlap safety."""
    conn = connect(path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


SCHEMA = """
CREATE TABLE IF NOT EXISTS rooms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    room_id INTEGER NOT NULL REFERENCES rooms(id),
    date TEXT NOT NULL,
    start_slot INTEGER NOT NULL,
    end_slot INTEGER NOT NULL,
    booker TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    CHECK (start_slot >= 0 AND end_slot <= %d AND end_slot > start_slot)
);
CREATE INDEX IF NOT EXISTS idx_bookings_room_date ON bookings(room_id, date);
CREATE TABLE IF NOT EXISTS cancellations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    booking_id INTEGER NOT NULL,
    room_id INTEGER NOT NULL,
    date TEXT NOT NULL,
    start_slot INTEGER NOT NULL,
    end_slot INTEGER NOT NULL,
    booker TEXT NOT NULL,
    cancelled_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_cancellations_date ON cancellations(date);
""" % SLOT_COUNT


def init_db(path=None):
    conn = connect(path)
    try:
        conn.executescript(SCHEMA)
        for name in ROOMS:
            conn.execute("INSERT OR IGNORE INTO rooms(name) VALUES (?)", (name,))
    finally:
        conn.close()


def list_rooms(path=None):
    conn = connect(path)
    try:
        return [dict(r) for r in conn.execute("SELECT id, name FROM rooms ORDER BY id")]
    finally:
        conn.close()


def room_by_name(name, path=None):
    conn = connect(path)
    try:
        row = conn.execute("SELECT id, name FROM rooms WHERE name = ?", (name,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def bookings_for_date(date, room_id=None, path=None):
    conn = connect(path)
    try:
        sql = (
            "SELECT b.id, b.room_id, r.name AS room, b.date, b.start_slot, b.end_slot, b.booker "
            "FROM bookings b JOIN rooms r ON r.id = b.room_id WHERE b.date = ?"
        )
        params = [date]
        if room_id is not None:
            sql += " AND b.room_id = ?"
            params.append(room_id)
        sql += " ORDER BY r.id, b.start_slot"
        return [dict(r) for r in conn.execute(sql, params)]
    finally:
        conn.close()


def upcoming_bookings(date=None, room_id=None, path=None):
    conn = connect(path)
    try:
        sql = (
            "SELECT b.id, b.room_id, r.name AS room, b.date, b.start_slot, b.end_slot, b.booker "
            "FROM bookings b JOIN rooms r ON r.id = b.room_id WHERE 1=1"
        )
        params = []
        if date:
            sql += " AND b.date = ?"
            params.append(date)
        if room_id is not None:
            sql += " AND b.room_id = ?"
            params.append(room_id)
        sql += " ORDER BY b.date, r.id, b.start_slot"
        return [dict(r) for r in conn.execute(sql, params)]
    finally:
        conn.close()


def get_booking(booking_id, path=None):
    conn = connect(path)
    try:
        row = conn.execute(
            "SELECT b.id, b.room_id, r.name AS room, b.date, b.start_slot, b.end_slot, b.booker "
            "FROM bookings b JOIN rooms r ON r.id = b.room_id WHERE b.id = ?",
            (booking_id,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def create_booking(room_id, date, start_slot, end_slot, booker, path=None):
    """Insert a booking atomically. Returns (booking_id, None) or (None, error)."""
    with transaction(path) as conn:
        clash = conn.execute(
            "SELECT id FROM bookings WHERE room_id = ? AND date = ? "
            "AND start_slot < ? AND end_slot > ? LIMIT 1",
            (room_id, date, end_slot, start_slot),
        ).fetchone()
        if clash:
            return None, "That time slot overlaps an existing booking for this room. Please choose another slot."
        cur = conn.execute(
            "INSERT INTO bookings(room_id, date, start_slot, end_slot, booker) VALUES (?, ?, ?, ?, ?)",
            (room_id, date, start_slot, end_slot, booker),
        )
        return cur.lastrowid, None


def cancel_booking(booking_id, path=None):
    """Remove a booking and record it in the cancellations log."""
    with transaction(path) as conn:
        row = conn.execute(
            "SELECT id, room_id, date, start_slot, end_slot, booker FROM bookings WHERE id = ?",
            (booking_id,),
        ).fetchone()
        if not row:
            return False
        conn.execute(
            "INSERT INTO cancellations(booking_id, room_id, date, start_slot, end_slot, booker) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (row["id"], row["room_id"], row["date"], row["start_slot"], row["end_slot"], row["booker"]),
        )
        conn.execute("DELETE FROM bookings WHERE id = ?", (booking_id,))
        return True


def dashboard_metrics(start_date, end_date, path=None):
    """Compute dashboard metrics for an inclusive booking-date range.

    Active bookings are rows in ``bookings``; cancelled bookings are rows in
    ``cancellations``. Both are filtered by ``start_date <= date <= end_date``.
    """
    conn = connect(path)
    try:
        rooms = [dict(r) for r in conn.execute("SELECT id, name FROM rooms ORDER BY id")]
        active = [dict(r) for r in conn.execute(
            "SELECT room_id, date, start_slot, end_slot FROM bookings "
            "WHERE date >= ? AND date <= ?", (start_date, end_date))]
        cancelled = [dict(r) for r in conn.execute(
            "SELECT room_id, date, start_slot, end_slot FROM cancellations "
            "WHERE date >= ? AND date <= ?", (start_date, end_date))]
    finally:
        conn.close()

    per_room = {r["id"]: {"id": r["id"], "name": r["name"], "count": 0, "minutes": 0,
                          "cancelled": 0} for r in rooms}
    weekday_counts = {}
    hour_counts = {}
    total_minutes = 0

    def add(rows, is_cancel):
        nonlocal total_minutes
        for b in rows:
            minutes = (b["end_slot"] - b["start_slot"]) * SLOT_MINUTES
            room = per_room.get(b["room_id"])
            if room is not None:
                if is_cancel:
                    room["cancelled"] += 1
                else:
                    room["count"] += 1
                    room["minutes"] += minutes
            if not is_cancel:
                total_minutes += minutes
                try:
                    import datetime as _dt
                    wd = _dt.date.fromisoformat(b["date"]).weekday()
                except (TypeError, ValueError):
                    wd = None
                if wd is not None:
                    weekday_counts[wd] = weekday_counts.get(wd, 0) + 1
                hour = DAY_START_MINUTES + b["start_slot"] * SLOT_MINUTES
                hour_counts[hour // 60] = hour_counts.get(hour // 60, 0) + 1

    add(active, False)
    add(cancelled, True)

    room_list = [per_room[r["id"]] for r in rooms]
    total_bookings = sum(r["count"] for r in room_list)
    total_cancelled = sum(r["cancelled"] for r in room_list)
    total_all = total_bookings + total_cancelled
    cancel_rate = (total_cancelled / total_all * 100.0) if total_all else 0.0

    weekday_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    busiest_weekday = None
    if weekday_counts:
        best = max(weekday_counts.items(), key=lambda kv: (kv[1], -kv[0]))
        busiest_weekday = {"name": weekday_names[best[0]], "count": best[1]}
    busiest_hour = None
    if hour_counts:
        best_h = max(hour_counts.items(), key=lambda kv: (kv[1], -kv[0]))
        busiest_hour = {"hour": best_h[0], "label": "%02d:00" % best_h[0], "count": best_h[1]}

    most_used = None
    least_used = None
    if room_list:
        most_used = max(room_list, key=lambda r: (r["count"], -r["id"]))
        least_used = min(room_list, key=lambda r: (r["count"], r["id"]))

    return {
        "start": start_date,
        "end": end_date,
        "rooms": room_list,
        "total_bookings": total_bookings,
        "total_cancelled": total_cancelled,
        "total_all": total_all,
        "total_minutes": total_minutes,
        "total_hours": round(total_minutes / 60.0, 1),
        "cancel_rate": round(cancel_rate, 1),
        "weekday_counts": [{"name": weekday_names[i], "count": weekday_counts.get(i, 0)} for i in range(7)],
        "hour_counts": [{"hour": h, "label": "%02d:00" % h, "count": hour_counts.get(h, 0)}
                        for h in range(8, 18)],
        "busiest_weekday": busiest_weekday,
        "busiest_hour": busiest_hour,
        "most_used": most_used,
        "least_used": least_used,
        "is_empty": total_all == 0,
    }
