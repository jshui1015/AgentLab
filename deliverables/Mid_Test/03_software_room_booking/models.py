"""Data layer for the meeting room booking system (SQLite)."""

import os
import sqlite3
from contextlib import contextmanager

ROOMS = ["Room A", "Room B", "Room C"]

# 30-minute slots from 08:00 to 18:00 (start slots 0..19, end slots 1..20)
SLOT_COUNT = 20
DAY_START_MINUTES = 8 * 60


def slot_label(index):
    """Return 'HH:MM' for a slot index (0 -> 08:00)."""
    minutes = DAY_START_MINUTES + index * 30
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
    with transaction(path) as conn:
        cur = conn.execute("DELETE FROM bookings WHERE id = ?", (booking_id,))
        return cur.rowcount > 0
