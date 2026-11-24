import os
import sqlite3
from datetime import datetime

from flask import Flask, g, jsonify, render_template, request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("BOOKINGS_DB", os.path.join(BASE_DIR, "bookings.db"))

app = Flask(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS rooms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    capacity INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    room_id INTEGER NOT NULL REFERENCES rooms(id),
    date TEXT NOT NULL,
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    booked_by TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_bookings_room_date
    ON bookings(room_id, date, status);
"""

SEED_ROOMS = [("Aurora", 8), ("Basalt", 4), ("Cobalt", 12)]


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.executescript(SCHEMA)
        count = conn.execute("SELECT COUNT(*) FROM rooms").fetchone()[0]
        if count == 0:
            conn.executemany(
                "INSERT INTO rooms (name, capacity) VALUES (?, ?)", SEED_ROOMS
            )
        conn.commit()
    finally:
        conn.close()


def parse_date(value):
    return datetime.strptime(value, "%Y-%m-%d").date()


def parse_time(value):
    return datetime.strptime(value, "%H:%M").time()


def booking_to_dict(row):
    return {
        "id": row["id"],
        "room_id": row["room_id"],
        "room_name": row["room_name"] if "room_name" in row.keys() else None,
        "date": row["date"],
        "start_time": row["start_time"],
        "end_time": row["end_time"],
        "title": row["title"],
        "booked_by": row["booked_by"],
        "status": row["status"],
        "created_at": row["created_at"],
    }


def validate_slot(payload):
    """Return (data, error_message). data is None when invalid."""
    if not isinstance(payload, dict):
        return None, "Request body must be a JSON object."
    required = ["room_id", "date", "start_time", "end_time"]
    missing = [f for f in required if payload.get(f) in (None, "")]
    if missing:
        return None, "Missing required field(s): " + ", ".join(missing)
    try:
        room_id = int(payload["room_id"])
    except (TypeError, ValueError):
        return None, "room_id must be an integer."
    try:
        day = parse_date(str(payload["date"]))
    except ValueError:
        return None, "date must be in YYYY-MM-DD format."
    try:
        start = parse_time(str(payload["start_time"]))
        end = parse_time(str(payload["end_time"]))
    except ValueError:
        return None, "start_time and end_time must be in HH:MM format."
    if end <= start:
        return None, "end_time must be later than start_time."
    start_dt = datetime.combine(day, start)
    end_dt = datetime.combine(day, end)
    if start_dt < datetime.now():
        return None, "Booking times must be in the future."
    return {
        "room_id": room_id,
        "date": day.isoformat(),
        "start_time": start.strftime("%H:%M"),
        "end_time": end.strftime("%H:%M"),
        "start_dt": start_dt,
        "end_dt": end_dt,
        "title": str(payload.get("title") or "").strip(),
        "booked_by": str(payload.get("booked_by") or "").strip(),
    }, None


def find_conflict(db, room_id, date, start_time, end_time):
    return db.execute(
        """SELECT * FROM bookings
           WHERE room_id = ? AND date = ? AND status = 'active'
             AND start_time < ? AND end_time > ?
           ORDER BY start_time LIMIT 1""",
        (room_id, date, end_time, start_time),
    ).fetchone()


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/rooms", methods=["GET"])
def list_rooms():
    db = get_db()
    rows = db.execute("SELECT * FROM rooms ORDER BY name").fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/availability", methods=["GET"])
def availability():
    payload = {
        "room_id": request.args.get("room_id"),
        "date": request.args.get("date"),
        "start_time": request.args.get("start_time"),
        "end_time": request.args.get("end_time"),
    }
    data, error = validate_slot(payload)
    if error:
        return jsonify({"error": error}), 400
    db = get_db()
    room = db.execute("SELECT * FROM rooms WHERE id = ?", (data["room_id"],)).fetchone()
    if room is None:
        return jsonify({"error": "Room not found."}), 404
    conflict = find_conflict(
        db, data["room_id"], data["date"], data["start_time"], data["end_time"]
    )
    if conflict is not None:
        return jsonify({
            "available": False,
            "room_id": data["room_id"],
            "date": data["date"],
            "start_time": data["start_time"],
            "end_time": data["end_time"],
            "conflict": booking_to_dict(conflict),
            "message": "Room is already booked for an overlapping time.",
        })
    return jsonify({
        "available": True,
        "room_id": data["room_id"],
        "date": data["date"],
        "start_time": data["start_time"],
        "end_time": data["end_time"],
        "message": "Room is available for this time range.",
    })


@app.route("/api/bookings", methods=["GET"])
def list_bookings():
    db = get_db()
    sql = (
        "SELECT b.*, r.name AS room_name FROM bookings b "
        "JOIN rooms r ON r.id = b.room_id WHERE 1=1"
    )
    params = []
    room_id = request.args.get("room_id")
    if room_id:
        sql += " AND b.room_id = ?"
        params.append(room_id)
    date = request.args.get("date")
    if date:
        sql += " AND b.date = ?"
        params.append(date)
    status = request.args.get("status")
    if status:
        sql += " AND b.status = ?"
        params.append(status)
    sql += " ORDER BY b.date, b.start_time, b.id"
    rows = db.execute(sql, params).fetchall()
    return jsonify([booking_to_dict(r) for r in rows])


@app.route("/api/bookings", methods=["POST"])
def create_booking():
    payload = request.get_json(silent=True)
    if payload is None:
        payload = request.form.to_dict()
    data, error = validate_slot(payload)
    if error:
        return jsonify({"error": error}), 400
    db = get_db()
    room = db.execute("SELECT * FROM rooms WHERE id = ?", (data["room_id"],)).fetchone()
    if room is None:
        return jsonify({"error": "Room not found."}), 404
    try:
        db.execute("BEGIN IMMEDIATE")
        conflict = find_conflict(
            db, data["room_id"], data["date"], data["start_time"], data["end_time"]
        )
        if conflict is not None:
            db.rollback()
            return jsonify({
                "error": "Conflict: the room is already booked for an overlapping time.",
                "conflict": booking_to_dict(conflict),
            }), 409
        cur = db.execute(
            """INSERT INTO bookings
               (room_id, date, start_time, end_time, title, booked_by, status, created_at)
               VALUES (?, ?, ?, ?, ?, ?, 'active', ?)""",
            (
                data["room_id"], data["date"], data["start_time"], data["end_time"],
                data["title"], data["booked_by"], datetime.now().isoformat(timespec="seconds"),
            ),
        )
        db.commit()
    except sqlite3.Error as exc:
        db.rollback()
        return jsonify({"error": "Database error: %s" % exc}), 500
    row = db.execute(
        "SELECT b.*, r.name AS room_name FROM bookings b JOIN rooms r ON r.id = b.room_id "
        "WHERE b.id = ?", (cur.lastrowid,)
    ).fetchone()
    return jsonify(booking_to_dict(row)), 201


@app.route("/api/bookings/<int:booking_id>/cancel", methods=["POST"])
def cancel_booking(booking_id):
    db = get_db()
    row = db.execute(
        "SELECT b.*, r.name AS room_name FROM bookings b JOIN rooms r ON r.id = b.room_id "
        "WHERE b.id = ?", (booking_id,)
    ).fetchone()
    if row is None:
        return jsonify({"error": "Booking not found."}), 404
    if row["status"] != "cancelled":
        db.execute("UPDATE bookings SET status = 'cancelled' WHERE id = ?", (booking_id,))
        db.commit()
        row = db.execute(
            "SELECT b.*, r.name AS room_name FROM bookings b JOIN rooms r ON r.id = b.room_id "
            "WHERE b.id = ?", (booking_id,)
        ).fetchone()
    return jsonify(booking_to_dict(row))


if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=5000, debug=False)
