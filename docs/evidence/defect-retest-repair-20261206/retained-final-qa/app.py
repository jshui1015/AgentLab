import os
import sqlite3
from datetime import datetime

from flask import Flask, g, jsonify, render_template, request

ROOM_NAMES = ["Room A", "Room B", "Room C", "Room D"]
SLOT_MINUTES = 30
DAY_START = 8 * 60
DAY_END = 18 * 60

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB_PATH = os.path.join(BASE_DIR, "meeting_rooms.db")


def db_path():
    return os.environ.get("MEETING_DB_PATH", DEFAULT_DB_PATH)


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(db_path(), timeout=30)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    conn = sqlite3.connect(db_path(), timeout=30)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute(
            """CREATE TABLE IF NOT EXISTS rooms (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS bookings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                room_id INTEGER NOT NULL REFERENCES rooms(id),
                date TEXT NOT NULL,
                start_min INTEGER NOT NULL,
                end_min INTEGER NOT NULL,
                booker TEXT NOT NULL,
                created_at TEXT NOT NULL
            )"""
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_bookings_room_date "
            "ON bookings(room_id, date)"
        )
        for name in ROOM_NAMES:
            conn.execute("INSERT OR IGNORE INTO rooms(name) VALUES (?)", (name,))
        conn.commit()
    finally:
        conn.close()


def slot_times():
    times = []
    for minutes in range(DAY_START, DAY_END + 1, SLOT_MINUTES):
        times.append(format_minutes(minutes))
    return times


def format_minutes(minutes):
    return "%02d:%02d" % (minutes // 60, minutes % 60)


def parse_time(value):
    """Return minutes since midnight, or None if invalid / not aligned."""
    if not isinstance(value, str):
        return None
    value = value.strip()
    try:
        parsed = datetime.strptime(value, "%H:%M")
    except ValueError:
        return None
    minutes = parsed.hour * 60 + parsed.minute
    if minutes % SLOT_MINUTES != 0:
        return None
    return minutes


def parse_date(value):
    if not isinstance(value, str):
        return None
    value = value.strip()
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        return None
    return parsed.strftime("%Y-%m-%d")


def get_rooms(db):
    return db.execute("SELECT id, name FROM rooms ORDER BY id").fetchall()


def find_room(db, room_value):
    if room_value is None:
        return None
    text = str(room_value).strip()
    if not text:
        return None
    if text.isdigit():
        row = db.execute("SELECT id, name FROM rooms WHERE id = ?", (int(text),)).fetchone()
        if row is not None:
            return row
    return db.execute("SELECT id, name FROM rooms WHERE name = ?", (text,)).fetchone()


def booking_to_dict(row):
    return {
        "id": row["id"],
        "room_id": row["room_id"],
        "room": row["room_name"],
        "date": row["date"],
        "start": format_minutes(row["start_min"]),
        "end": format_minutes(row["end_min"]),
        "booker": row["booker"],
    }


BOOKING_SELECT = (
    "SELECT b.id, b.room_id, r.name AS room_name, b.date, b.start_min, b.end_min, b.booker "
    "FROM bookings b JOIN rooms r ON r.id = b.room_id "
)


def error(message, status=400):
    return jsonify({"ok": False, "error": message}), status


def create_app():
    app = Flask(__name__)
    app.teardown_appcontext(close_db)

    @app.route("/")
    def index():
        db = get_db()
        rooms = get_rooms(db)
        return render_template(
            "index.html",
            rooms=rooms,
            room_names=[r["name"] for r in rooms],
            slot_times=slot_times(),
        )

    @app.route("/api/rooms")
    def api_rooms():
        db = get_db()
        return jsonify({"ok": True, "rooms": [dict(r) for r in get_rooms(db)]})

    @app.route("/api/availability")
    def api_availability():
        db = get_db()
        date = parse_date(request.args.get("date"))
        if date is None:
            return error("Please provide a valid date (YYYY-MM-DD).")
        rooms = get_rooms(db)
        rows = db.execute(
            BOOKING_SELECT + "WHERE b.date = ? ORDER BY b.start_min", (date,)
        ).fetchall()
        by_room = {}
        for row in rows:
            by_room.setdefault(row["room_id"], []).append(row)
        times = slot_times()
        result = []
        for room in rooms:
            slots = []
            for i in range(len(times) - 1):
                start_min = DAY_START + i * SLOT_MINUTES
                end_min = start_min + SLOT_MINUTES
                occupant = None
                for row in by_room.get(room["id"], []):
                    if row["start_min"] < end_min and start_min < row["end_min"]:
                        occupant = row
                        break
                slot = {"start": times[i], "end": times[i + 1], "free": occupant is None}
                if occupant is not None:
                    slot["booker"] = occupant["booker"]
                    slot["booking_id"] = occupant["id"]
                slots.append(slot)
            result.append({"room_id": room["id"], "room": room["name"], "slots": slots})
        return jsonify({"ok": True, "date": date, "slot_times": times, "rooms": result})

    @app.route("/api/bookings")
    def api_bookings():
        db = get_db()
        clauses = []
        params = []
        date_arg = request.args.get("date")
        if date_arg:
            date = parse_date(date_arg)
            if date is None:
                return error("Please provide a valid date (YYYY-MM-DD).")
            clauses.append("b.date = ?")
            params.append(date)
        room_arg = request.args.get("room")
        if room_arg:
            room = find_room(db, room_arg)
            if room is None:
                return error("Unknown room.")
            clauses.append("b.room_id = ?")
            params.append(room["id"])
        sql = BOOKING_SELECT
        if clauses:
            sql += "WHERE " + " AND ".join(clauses) + " "
        sql += "ORDER BY b.date, b.start_min, r.id"
        rows = db.execute(sql, params).fetchall()
        return jsonify({"ok": True, "bookings": [booking_to_dict(r) for r in rows]})

    @app.route("/book", methods=["POST"])
    @app.route("/api/bookings", methods=["POST"])
    def book():
        data = request.get_json(silent=True) or request.form
        db = get_db()

        room = find_room(db, data.get("room") or data.get("room_id"))
        if room is None:
            return error("Please choose a valid room.")

        date = parse_date(data.get("date"))
        if date is None:
            return error("Please provide a valid date (YYYY-MM-DD).")

        start_min = parse_time(data.get("start") or data.get("start_time"))
        end_min = parse_time(data.get("end") or data.get("end_time"))
        if start_min is None or end_min is None:
            return error("Start and end times must be valid times on 30-minute boundaries (HH:MM).")
        if start_min >= end_min:
            return error("Start time must be before end time.")
        if start_min < DAY_START or end_min > DAY_END:
            return error("Bookings must be within %s-%s." % (format_minutes(DAY_START), format_minutes(DAY_END)))

        booker = data.get("booker") or data.get("name") or ""
        booker = str(booker).strip()
        if not booker:
            return error("Please enter the booker name.")

        try:
            db.execute("BEGIN IMMEDIATE")
            conflict = db.execute(
                "SELECT id FROM bookings WHERE room_id = ? AND date = ? "
                "AND start_min < ? AND ? < end_min LIMIT 1",
                (room["id"], date, end_min, start_min),
            ).fetchone()
            if conflict is not None:
                db.rollback()
                return error("That time slot is already booked for %s on %s." % (room["name"], date), 409)
            cursor = db.execute(
                "INSERT INTO bookings(room_id, date, start_min, end_min, booker, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (room["id"], date, start_min, end_min, booker, datetime.utcnow().isoformat()),
            )
            booking_id = cursor.lastrowid
            db.commit()
        except sqlite3.OperationalError:
            db.rollback()
            return error("The booking could not be completed, please try again.", 409)

        row = db.execute(BOOKING_SELECT + "WHERE b.id = ?", (booking_id,)).fetchone()
        return jsonify({"ok": True, "booking": booking_to_dict(row)}), 201

    @app.route("/cancel/<int:booking_id>", methods=["POST"])
    @app.route("/api/bookings/<int:booking_id>/cancel", methods=["POST"])
    @app.route("/api/bookings/<int:booking_id>", methods=["DELETE"])
    def cancel(booking_id):
        db = get_db()
        cursor = db.execute("DELETE FROM bookings WHERE id = ?", (booking_id,))
        db.commit()
        if cursor.rowcount == 0:
            return error("Booking not found.", 404)
        return jsonify({"ok": True, "cancelled": booking_id})

    return app


init_db()
app = create_app()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=False)
