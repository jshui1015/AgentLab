"""Shared meeting room booking app (Flask + SQLite).

Run:  python app.py   (then open http://127.0.0.1:5000)
Data: SQLite file under $AGENTLAB_DATA_DIR (default: ./data).
"""
import os
import sqlite3
from datetime import date as date_cls

from flask import Flask, g, jsonify, request

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("AGENTLAB_DATA_DIR") or os.path.join(APP_DIR, "data")
DB_PATH = os.path.join(DATA_DIR, "bookings.db")

SLOT_MINUTES = 30
DAY_START = 8 * 60   # 08:00
DAY_END = 20 * 60    # 20:00
ROOMS = [("Aurora", 8), ("Birch", 4), ("Cedar", 12)]

app = Flask(__name__)


# ---------------------------------------------------------------- database
def get_db():
    if "db" not in g:
        os.makedirs(DATA_DIR, exist_ok=True)
        conn = sqlite3.connect(DB_PATH, timeout=30, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=30000")
        g.db = conn
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_db():
    os.makedirs(DATA_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30, isolation_level=None)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute(
            """CREATE TABLE IF NOT EXISTS rooms (
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   name TEXT NOT NULL UNIQUE,
                   capacity INTEGER NOT NULL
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
                   created_at TEXT NOT NULL DEFAULT (datetime('now'))
               )"""
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_bookings_room_date "
            "ON bookings(room_id, date)"
        )
        for name, capacity in ROOMS:
            conn.execute(
                "INSERT OR IGNORE INTO rooms(name, capacity) VALUES (?, ?)",
                (name, capacity),
            )
    finally:
        conn.close()


# ---------------------------------------------------------------- helpers
def parse_hhmm(value):
    """'09:30' -> 570. Returns None when malformed."""
    if not isinstance(value, str) or ":" not in value:
        return None
    try:
        hh, mm = value.strip().split(":")
        hh, mm = int(hh), int(mm)
    except ValueError:
        return None
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        return None
    return hh * 60 + mm


def fmt_hhmm(minutes):
    return "%02d:%02d" % (minutes // 60, minutes % 60)


def valid_date(value):
    try:
        date_cls.fromisoformat(value)
        return True
    except (TypeError, ValueError):
        return False


def slot_list():
    return list(range(DAY_START, DAY_END, SLOT_MINUTES))


def booking_dict(row):
    return {
        "id": row["id"],
        "room_id": row["room_id"],
        "room": row["room_name"],
        "date": row["date"],
        "start": fmt_hhmm(row["start_min"]),
        "end": fmt_hhmm(row["end_min"]),
        "booker": row["booker"],
    }


BOOKING_SELECT = (
    "SELECT b.id, b.room_id, r.name AS room_name, b.date, b.start_min, "
    "b.end_min, b.booker FROM bookings b JOIN rooms r ON r.id = b.room_id"
)


# ---------------------------------------------------------------- API
def api_error(message, status=400):
    return jsonify({"ok": False, "error": message}), status


@app.get("/api/rooms")
def api_rooms():
    rows = get_db().execute("SELECT id, name, capacity FROM rooms ORDER BY id").fetchall()
    return jsonify({"ok": True, "rooms": [dict(r) for r in rows]})


@app.get("/api/availability")
def api_availability():
    day = request.args.get("date") or date_cls.today().isoformat()
    if not valid_date(day):
        return api_error("Date must be in YYYY-MM-DD format.")
    db = get_db()
    rooms = db.execute("SELECT id, name, capacity FROM rooms ORDER BY id").fetchall()
    bookings = db.execute(
        BOOKING_SELECT + " WHERE b.date = ? ORDER BY b.start_min", (day,)
    ).fetchall()
    slots = slot_list()
    result = []
    for room in rooms:
        room_bookings = [b for b in bookings if b["room_id"] == room["id"]]
        slot_rows = []
        for start in slots:
            end = start + SLOT_MINUTES
            hit = next(
                (b for b in room_bookings
                 if b["start_min"] < end and b["end_min"] > start),
                None,
            )
            slot_rows.append({
                "start": fmt_hhmm(start),
                "end": fmt_hhmm(end),
                "free": hit is None,
                "booker": hit["booker"] if hit else None,
                "booking_id": hit["id"] if hit else None,
            })
        result.append({
            "id": room["id"],
            "name": room["name"],
            "capacity": room["capacity"],
            "slots": slot_rows,
        })
    return jsonify({"ok": True, "date": day, "rooms": result})


@app.get("/api/bookings")
def api_bookings():
    day = request.args.get("date")
    room_id = request.args.get("room_id")
    sql = BOOKING_SELECT
    params = []
    where = []
    if day:
        if not valid_date(day):
            return api_error("Date must be in YYYY-MM-DD format.")
        where.append("b.date = ?")
        params.append(day)
    if room_id:
        try:
            params.append(int(room_id))
        except ValueError:
            return api_error("room_id must be an integer.")
        where.append("b.room_id = ?")
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY b.date, b.start_min, r.name"
    rows = get_db().execute(sql, params).fetchall()
    return jsonify({"ok": True, "bookings": [booking_dict(r) for r in rows]})


@app.post("/api/bookings")
def api_create_booking():
    data = request.get_json(silent=True) or request.form
    room_id = data.get("room_id")
    day = (data.get("date") or "").strip()
    start = parse_hhmm(data.get("start"))
    end = parse_hhmm(data.get("end"))
    booker = (data.get("booker") or "").strip()

    try:
        room_id = int(room_id)
    except (TypeError, ValueError):
        return api_error("Please choose a room.")
    if not valid_date(day):
        return api_error("Please provide a valid date (YYYY-MM-DD).")
    if start is None or end is None:
        return api_error("Start and end times must be HH:MM.")
    if start % SLOT_MINUTES or end % SLOT_MINUTES:
        return api_error("Times must align to 30-minute slots.")
    if start < DAY_START or end > DAY_END or end <= start:
        return api_error(
            "Booking must be within %s-%s and end after start."
            % (fmt_hhmm(DAY_START), fmt_hhmm(DAY_END))
        )
    if not booker:
        return api_error("Please enter your name.")
    if len(booker) > 80:
        return api_error("Name is too long (max 80 characters).")

    db = get_db()
    try:
        db.execute("BEGIN IMMEDIATE")
        room = db.execute("SELECT id FROM rooms WHERE id = ?", (room_id,)).fetchone()
        if room is None:
            db.execute("ROLLBACK")
            return api_error("Unknown room.", 404)
        clash = db.execute(
            "SELECT booker, start_min, end_min FROM bookings "
            "WHERE room_id = ? AND date = ? AND start_min < ? AND end_min > ? "
            "LIMIT 1",
            (room_id, day, end, start),
        ).fetchone()
        if clash is not None:
            db.execute("ROLLBACK")
            return api_error(
                "That slot is already booked (%s-%s by %s). Please pick another time."
                % (fmt_hhmm(clash["start_min"]), fmt_hhmm(clash["end_min"]),
                   clash["booker"]),
                409,
            )
        cur = db.execute(
            "INSERT INTO bookings(room_id, date, start_min, end_min, booker) "
            "VALUES (?, ?, ?, ?, ?)",
            (room_id, day, start, end, booker),
        )
        new_id = cur.lastrowid
        db.execute("COMMIT")
    except sqlite3.OperationalError as exc:
        try:
            db.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        return api_error("Could not save booking, please retry: %s" % exc, 503)

    row = db.execute(BOOKING_SELECT + " WHERE b.id = ?", (new_id,)).fetchone()
    return jsonify({"ok": True, "booking": booking_dict(row)}), 201


@app.post("/api/bookings/<int:booking_id>/cancel")
def api_cancel_booking(booking_id):
    db = get_db()
    cur = db.execute("DELETE FROM bookings WHERE id = ?", (booking_id,))
    if cur.rowcount == 0:
        return api_error("Booking not found (it may already be cancelled).", 404)
    return jsonify({"ok": True, "cancelled": booking_id})


# ---------------------------------------------------------------- page
INDEX_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Meeting Room Booking</title>
<style>
  :root { --line:#d7dbe0; --accent:#2563eb; --free:#e8f7ee; --busy:#fde8e8; }
  * { box-sizing: border-box; }
  body { font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
         margin: 0; background:#f5f7fa; color:#1f2937; }
  header { background:#1e3a8a; color:#fff; padding:18px 24px; }
  header h1 { margin:0; font-size:22px; }
  header p { margin:4px 0 0; opacity:.85; font-size:14px; }
  main { max-width:1100px; margin:0 auto; padding:20px; }
  section { background:#fff; border:1px solid var(--line); border-radius:10px;
            padding:16px 18px; margin-bottom:18px; }
  h2 { margin:0 0 12px; font-size:17px; }
  label { font-size:13px; font-weight:600; display:block; margin-bottom:4px; }
  input, select, button { font: inherit; }
  input, select { padding:7px 9px; border:1px solid var(--line); border-radius:6px; }
  button { padding:8px 14px; border:0; border-radius:6px; background:var(--accent);
           color:#fff; cursor:pointer; }
  button.secondary { background:#64748b; }
  button.danger { background:#dc2626; padding:4px 10px; font-size:13px; }
  .row { display:flex; flex-wrap:wrap; gap:12px; align-items:flex-end; }
  .field { display:flex; flex-direction:column; }
  #flash { margin-bottom:14px; padding:10px 14px; border-radius:8px; display:none; }
  #flash.error { display:block; background:#fee2e2; color:#991b1b; border:1px solid #fca5a5; }
  #flash.success { display:block; background:#dcfce7; color:#166534; border:1px solid #86efac; }
  .room { border:1px solid var(--line); border-radius:8px; padding:12px; margin-bottom:12px; }
  .room h3 { margin:0 0 8px; font-size:15px; }
  .room h3 span { font-weight:400; color:#6b7280; font-size:13px; }
  .slots { display:grid; grid-template-columns:repeat(auto-fill, minmax(120px, 1fr)); gap:6px; }
  .slot { border:1px solid var(--line); border-radius:6px; padding:6px 8px; font-size:12px; }
  .slot.free { background:var(--free); }
  .slot.busy { background:var(--busy); }
  .slot b { display:block; font-size:12px; }
  .slot small { color:#4b5563; }
  table { width:100%; border-collapse:collapse; font-size:14px; }
  th, td { text-align:left; padding:8px; border-bottom:1px solid var(--line); }
  th { background:#f1f5f9; font-size:13px; }
  .muted { color:#6b7280; font-size:13px; }
  ol { margin:0; padding-left:20px; font-size:14px; line-height:1.7; }
</style>
</head>
<body>
<header>
  <h1>Meeting Room Booking</h1>
  <p>One shared calendar for the whole team &mdash; no login needed.</p>
</header>
<main>
  <div id="flash" role="status" aria-live="polite"></div>

  <section>
    <h2>How to use</h2>
    <ol>
      <li><b>Check availability:</b> pick a date and press <i>Show availability</i>. Every room shows its 30-minute slots; green = free, red = booked (with the booker's name).</li>
      <li><b>Book a room:</b> choose a room, date, start and end time (30-minute steps, 08:00&ndash;20:00) and type your name. Consecutive slots are fine &mdash; just pick a later end time.</li>
      <li><b>Overlaps are blocked:</b> if the slot is taken the server rejects the booking and shows an error; nothing is saved.</li>
      <li><b>Cancel:</b> find the booking in <i>Upcoming bookings</i> and press <i>Cancel</i>. You will be asked to confirm. Anyone may cancel.</li>
    </ol>
  </section>

  <section>
    <h2>Check availability</h2>
    <div class="row">
      <div class="field"><label for="avail-date">Date</label><input type="date" id="avail-date"></div>
      <button id="avail-btn">Show availability</button>
    </div>
    <div id="availability" style="margin-top:14px"></div>
  </section>

  <section>
    <h2>Book a room</h2>
    <form id="book-form" class="row">
      <div class="field"><label for="b-room">Room</label><select id="b-room" required></select></div>
      <div class="field"><label for="b-date">Date</label><input type="date" id="b-date" required></div>
      <div class="field"><label for="b-start">Start</label><select id="b-start" required></select></div>
      <div class="field"><label for="b-end">End</label><select id="b-end" required></select></div>
      <div class="field"><label for="b-name">Your name</label><input type="text" id="b-name" maxlength="80" required placeholder="e.g. Sam"></div>
      <button type="submit">Book</button>
    </form>
  </section>

  <section>
    <h2>Upcoming bookings</h2>
    <div class="row" style="margin-bottom:12px">
      <div class="field"><label for="list-date">Filter by date (optional)</label><input type="date" id="list-date"></div>
      <div class="field"><label for="list-room">Filter by room</label><select id="list-room"><option value="">All rooms</option></select></div>
      <button id="list-btn" class="secondary">Refresh list</button>
    </div>
    <table>
      <thead><tr><th>Room</th><th>Date</th><th>Time</th><th>Booked by</th><th>Action</th></tr></thead>
      <tbody id="bookings-body"><tr><td colspan="5" class="muted">Loading&hellip;</td></tr></tbody>
    </table>
  </section>
</main>
<script>
(function () {
  var DAY_START = 8, DAY_END = 20, STEP = 30;
  var flash = document.getElementById('flash');

  function showFlash(msg, kind) {
    flash.textContent = msg;
    flash.className = kind || 'success';
    if (!msg) { flash.className = ''; flash.style.display = 'none'; }
  }
  function today() {
    var d = new Date();
    return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
  }
  function hhmm(mins) {
    return String(Math.floor(mins / 60)).padStart(2, '0') + ':' + String(mins % 60).padStart(2, '0');
  }
  function fillTimeSelects() {
    var start = document.getElementById('b-start'), end = document.getElementById('b-end');
    for (var m = DAY_START * 60; m < DAY_END * 60; m += STEP) {
      start.add(new Option(hhmm(m), hhmm(m)));
    }
    for (var n = DAY_START * 60 + STEP; n <= DAY_END * 60; n += STEP) {
      end.add(new Option(hhmm(n), hhmm(n)));
    }
    start.value = '09:00'; end.value = '10:00';
  }
  function loadRooms() {
    return fetch('/api/rooms').then(function (r) { return r.json(); }).then(function (data) {
      var sel = document.getElementById('b-room'), filter = document.getElementById('list-room');
      data.rooms.forEach(function (room) {
        sel.add(new Option(room.name + ' (capacity ' + room.capacity + ')', room.id));
        filter.add(new Option(room.name, room.id));
      });
    });
  }
  function renderAvailability(day) {
    var box = document.getElementById('availability');
    box.innerHTML = '<p class="muted">Loading&hellip;</p>';
    fetch('/api/availability?date=' + encodeURIComponent(day))
      .then(function (r) { return r.json(); })
      .then(function (data) {
        if (!data.ok) { box.innerHTML = ''; showFlash(data.error, 'error'); return; }
        box.innerHTML = '';
        data.rooms.forEach(function (room) {
          var wrap = document.createElement('div'); wrap.className = 'room';
          var h = document.createElement('h3');
          h.textContent = room.name + ' ';
          var cap = document.createElement('span'); cap.textContent = 'capacity ' + room.capacity;
          h.appendChild(cap); wrap.appendChild(h);
          var grid = document.createElement('div'); grid.className = 'slots';
          room.slots.forEach(function (s) {
            var cell = document.createElement('div');
            cell.className = 'slot ' + (s.free ? 'free' : 'busy');
            var b = document.createElement('b'); b.textContent = s.start + '\u2013' + s.end;
            var small = document.createElement('small');
            small.textContent = s.free ? 'Free' : 'Booked: ' + s.booker;
            cell.appendChild(b); cell.appendChild(small); grid.appendChild(cell);
          });
          wrap.appendChild(grid); box.appendChild(wrap);
        });
      });
  }
  function loadBookings() {
    var day = document.getElementById('list-date').value;
    var room = document.getElementById('list-room').value;
    var qs = [];
    if (day) qs.push('date=' + encodeURIComponent(day));
    if (room) qs.push('room_id=' + encodeURIComponent(room));
    fetch('/api/bookings' + (qs.length ? '?' + qs.join('&') : ''))
      .then(function (r) { return r.json(); })
      .then(function (data) {
        var body = document.getElementById('bookings-body');
        body.innerHTML = '';
        if (!data.ok) { showFlash(data.error, 'error'); return; }
        if (!data.bookings.length) {
          var tr = document.createElement('tr');
          var td = document.createElement('td'); td.colSpan = 5; td.className = 'muted';
          td.textContent = 'No bookings yet.'; tr.appendChild(td); body.appendChild(tr); return;
        }
        data.bookings.forEach(function (bk) {
          var tr = document.createElement('tr');
          [bk.room, bk.date, bk.start + '\u2013' + bk.end, bk.booker].forEach(function (v) {
            var td = document.createElement('td'); td.textContent = v; tr.appendChild(td);
          });
          var td = document.createElement('td');
          var btn = document.createElement('button');
          btn.className = 'danger'; btn.textContent = 'Cancel';
          btn.addEventListener('click', function () {
            if (!window.confirm('Cancel the booking for ' + bk.room + ' on ' + bk.date + ' (' + bk.start + '\u2013' + bk.end + ')?')) return;
            fetch('/api/bookings/' + bk.id + '/cancel', { method: 'POST' })
              .then(function (r) { return r.json(); })
              .then(function (res) {
                if (res.ok) { showFlash('Booking cancelled.', 'success'); }
                else { showFlash(res.error, 'error'); }
                loadBookings();
                renderAvailability(document.getElementById('avail-date').value);
              });
          });
          td.appendChild(btn); tr.appendChild(td); body.appendChild(tr);
        });
      });
  }

  document.getElementById('avail-btn').addEventListener('click', function () {
    renderAvailability(document.getElementById('avail-date').value);
  });
  document.getElementById('list-btn').addEventListener('click', loadBookings);
  document.getElementById('book-form').addEventListener('submit', function (ev) {
    ev.preventDefault();
    var payload = {
      room_id: document.getElementById('b-room').value,
      date: document.getElementById('b-date').value,
      start: document.getElementById('b-start').value,
      end: document.getElementById('b-end').value,
      booker: document.getElementById('b-name').value
    };
    fetch('/api/bookings', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload)
    }).then(function (r) { return r.json().then(function (d) { return { status: r.status, data: d }; }); })
      .then(function (res) {
        if (res.data.ok) {
          showFlash('Booked ' + res.data.booking.room + ' on ' + res.data.booking.date + ' ' + res.data.booking.start + '\u2013' + res.data.booking.end + '.', 'success');
          document.getElementById('avail-date').value = payload.date;
          renderAvailability(payload.date);
          loadBookings();
        } else {
          showFlash(res.data.error || 'Booking failed.', 'error');
        }
      });
  });

  var t = today();
  document.getElementById('avail-date').value = t;
  document.getElementById('b-date').value = t;
  fillTimeSelects();
  loadRooms().then(function () {
    renderAvailability(t);
    loadBookings();
  });
})();
</script>
</body>
</html>
"""


@app.get("/")
def index():
    return INDEX_HTML


init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")), debug=False)
