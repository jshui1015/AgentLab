#!/usr/bin/env python3
"""Offline workshop registration application (Python standard library only).

Run:  python app.py [--db PATH] [--host HOST] [--port PORT]
"""

import argparse
import html
import os
import sqlite3
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

DEFAULT_DB = os.environ.get("WORKSHOP_DB", "workshop.db")

SEED_SESSIONS = [
    ("Intro to Python", "Monday 10:00-12:00, Room A", 3, ["Alice", "Bob", "Cara"]),
    ("Public Speaking", "Tuesday 14:00-16:00, Room B", 4, ["Dan"]),
    ("Bike Repair Basics", "Wednesday 09:00-11:00, Workshop", 2, []),
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    details TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0)
);
CREATE TABLE IF NOT EXISTS registrations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES sessions(id),
    member TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('confirmed', 'waiting')),
    checked_in INTEGER NOT NULL DEFAULT 0,
    UNIQUE (session_id, member)
);
"""


class RegistrationError(Exception):
    """Raised when a registration rule is violated."""


class WorkshopStore:
    """SQLite-backed workshop registration store."""

    def __init__(self, db_path):
        self.db_path = db_path
        self._lock = threading.RLock()
        self._init_db()

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.db_path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_db(self):
        with self._lock, self._connect() as conn:
            conn.executescript(SCHEMA)
            count = conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
            if count == 0:
                for title, details, capacity, members in SEED_SESSIONS:
                    cur = conn.execute(
                        "INSERT INTO sessions (title, details, capacity) VALUES (?, ?, ?)",
                        (title, details, capacity),
                    )
                    sid = cur.lastrowid
                    for member in members:
                        conn.execute(
                            "INSERT INTO registrations (session_id, member, status) VALUES (?, ?, 'confirmed')",
                            (sid, member),
                        )

    # ---- queries -------------------------------------------------------
    def list_sessions(self, member=None):
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM sessions ORDER BY id").fetchall()
            result = []
            for row in rows:
                sid = row["id"]
                confirmed = conn.execute(
                    "SELECT COUNT(*) FROM registrations WHERE session_id=? AND status='confirmed'",
                    (sid,),
                ).fetchone()[0]
                waiting = conn.execute(
                    "SELECT member FROM registrations WHERE session_id=? AND status='waiting' ORDER BY id",
                    (sid,),
                ).fetchall()
                waiting_names = [w["member"] for w in waiting]
                status = "not registered"
                if member:
                    reg = conn.execute(
                        "SELECT status FROM registrations WHERE session_id=? AND member=?",
                        (sid, member),
                    ).fetchone()
                    if reg:
                        if reg["status"] == "confirmed":
                            status = "confirmed"
                        else:
                            status = "waiting-list position %d" % (waiting_names.index(member) + 1)
                result.append(
                    {
                        "id": sid,
                        "title": row["title"],
                        "details": row["details"],
                        "capacity": row["capacity"],
                        "confirmed": confirmed,
                        "available": max(0, row["capacity"] - confirmed),
                        "waiting": waiting_names,
                        "member_status": status,
                    }
                )
            return result

    def get_session(self, session_id):
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
            return dict(row) if row else None

    def participant_list(self, session_id):
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT member, status, checked_in FROM registrations WHERE session_id=? ORDER BY id",
                (session_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    # ---- mutations -----------------------------------------------------
    def register(self, session_id, member):
        member = (member or "").strip()
        if not member:
            raise RegistrationError("Please enter your name to register.")
        with self._lock, self._connect() as conn:
            session = conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
            if session is None:
                raise RegistrationError("Session not found.")
            existing = conn.execute(
                "SELECT status FROM registrations WHERE session_id=? AND member=?",
                (session_id, member),
            ).fetchone()
            if existing:
                raise RegistrationError(
                    "%s is already registered for %s (%s). Duplicate registration is not allowed."
                    % (member, session["title"], existing["status"])
                )
            confirmed = conn.execute(
                "SELECT COUNT(*) FROM registrations WHERE session_id=? AND status='confirmed'",
                (session_id,),
            ).fetchone()[0]
            status = "confirmed" if confirmed < session["capacity"] else "waiting"
            conn.execute(
                "INSERT INTO registrations (session_id, member, status) VALUES (?, ?, ?)",
                (session_id, member, status),
            )
            return status

    def cancel(self, session_id, member):
        member = (member or "").strip()
        with self._lock, self._connect() as conn:
            reg = conn.execute(
                "SELECT id, status FROM registrations WHERE session_id=? AND member=?",
                (session_id, member),
            ).fetchone()
            if reg is None:
                raise RegistrationError("%s is not registered for this session." % (member or "This member"))
            conn.execute("DELETE FROM registrations WHERE id=?", (reg["id"],))
            promoted = None
            if reg["status"] == "confirmed":
                nxt = conn.execute(
                    "SELECT id, member FROM registrations WHERE session_id=? AND status='waiting' ORDER BY id LIMIT 1",
                    (session_id,),
                ).fetchone()
                if nxt:
                    conn.execute("UPDATE registrations SET status='confirmed' WHERE id=?", (nxt["id"],))
                    promoted = nxt["member"]
            return {"cancelled_status": reg["status"], "promoted": promoted}

    def check_in(self, session_id, member):
        member = (member or "").strip()
        with self._lock, self._connect() as conn:
            reg = conn.execute(
                "SELECT id, status FROM registrations WHERE session_id=? AND member=?",
                (session_id, member),
            ).fetchone()
            if reg is None:
                raise RegistrationError("%s is not registered for this session." % (member or "This member"))
            if reg["status"] != "confirmed":
                raise RegistrationError("Only confirmed participants can be checked in.")
            conn.execute("UPDATE registrations SET checked_in=1 WHERE id=?", (reg["id"],))


# ---- HTML rendering ----------------------------------------------------

def esc(value):
    return html.escape(str(value), quote=True)


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>{title}</title>
<style>
body{{font-family:sans-serif;max-width:900px;margin:2rem auto;padding:0 1rem;}}
.card{{border:1px solid #ccc;border-radius:6px;padding:1rem;margin:1rem 0;}}
.badge{{display:inline-block;padding:2px 8px;border-radius:4px;background:#eee;}}
.msg{{padding:.6rem;border-radius:4px;margin:.5rem 0;}}
.ok{{background:#e6f4ea;}} .err{{background:#fdecea;}}
table{{border-collapse:collapse;width:100%;}} td,th{{border:1px solid #ccc;padding:4px 8px;text-align:left;}}
</style></head><body>
<nav><a href="/">Home</a> | <a href="/sessions">Sessions</a> | <a href="/organizer">Organizer</a></nav>
<h1>{title}</h1>
{body}
</body></html>"""


def render_home():
    body = (
        "<p>Local workshop registration for the student society.</p>"
        "<ul><li><a href=\"/sessions\">Sessions</a> &mdash; members view sessions, register and cancel.</li>"
        "<li><a href=\"/organizer\">Organizer</a> &mdash; participant lists and check-in.</li></ul>"
    )
    return PAGE.format(title="Workshop Registration", body=body)


def render_sessions(store, member, message=None, error=None):
    parts = []
    if message:
        parts.append('<div class="msg ok">%s</div>' % esc(message))
    if error:
        parts.append('<div class="msg err">%s</div>' % esc(error))
    parts.append(
        '<form method="get" action="/sessions">Your name: '
        '<input name="member" value="%s"> <button type="submit">Show my status</button></form>' % esc(member or "")
    )
    for s in store.list_sessions(member or None):
        parts.append('<div class="card">')
        parts.append("<h2>%s</h2>" % esc(s["title"]))
        parts.append("<p>%s</p>" % esc(s["details"]))
        parts.append(
            "<p>Capacity: %d &middot; Confirmed: %d &middot; Available: %d &middot; Waiting list: %d</p>"
            % (s["capacity"], s["confirmed"], s["available"], len(s["waiting"]))
        )
        parts.append('<p>Your status: <span class="badge">%s</span></p>' % esc(s["member_status"]))
        parts.append(
            '<form method="post" action="/sessions/%d/register">'
            '<input type="hidden" name="member" value="%s">'
            '<button type="submit">Register</button></form>'
            % (s["id"], esc(member or ""))
        )
        parts.append(
            '<form method="post" action="/sessions/%d/cancel">'
            '<input type="hidden" name="member" value="%s">'
            '<button type="submit">Cancel</button></form>'
            % (s["id"], esc(member or ""))
        )
        parts.append("</div>")
    return PAGE.format(title="Sessions", body="\n".join(parts))


def render_organizer(store, message=None, error=None):
    parts = []
    if message:
        parts.append('<div class="msg ok">%s</div>' % esc(message))
    if error:
        parts.append('<div class="msg err">%s</div>' % esc(error))
    for s in store.list_sessions():
        parts.append('<div class="card">')
        parts.append("<h2>%s</h2>" % esc(s["title"]))
        parts.append("<p>%s</p>" % esc(s["details"]))
        parts.append(
            "<p>Capacity: %d &middot; Confirmed: %d &middot; Available: %d</p>"
            % (s["capacity"], s["confirmed"], s["available"])
        )
        rows = store.participant_list(s["id"])
        if not rows:
            parts.append("<p>No participants yet.</p>")
        else:
            parts.append("<table><tr><th>Member</th><th>Status</th><th>Checked in</th><th>Action</th></tr>")
            for r in rows:
                action = ""
                if r["status"] == "confirmed" and not r["checked_in"]:
                    action = (
                        '<form method="post" action="/organizer/%d/checkin">'
                        '<input type="hidden" name="member" value="%s">'
                        '<button type="submit">Check in</button></form>' % (s["id"], esc(r["member"]))
                    )
                parts.append(
                    "<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>"
                    % (esc(r["member"]), esc(r["status"]), "yes" if r["checked_in"] else "no", action)
                )
            parts.append("</table>")
        parts.append("</div>")
    return PAGE.format(title="Organizer", body="\n".join(parts))


# ---- HTTP layer --------------------------------------------------------

def make_handler(store):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):  # keep test output quiet
            pass

        def _send(self, status, body, headers=None):
            data = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def _form(self):
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length).decode("utf-8") if length else ""
            return {k: v[0] for k, v in parse_qs(raw).items()}

        def do_GET(self):
            parsed = urlparse(self.path)
            path = parsed.path
            query = parse_qs(parsed.query)
            if path == "/":
                self._send(200, render_home())
            elif path == "/sessions":
                member = query.get("member", [""])[0]
                self._send(200, render_sessions(store, member))
            elif path == "/organizer":
                self._send(200, render_organizer(store))
            else:
                self._send(404, PAGE.format(title="Not found", body="<p>Page not found.</p>"))

        def do_POST(self):
            path = urlparse(self.path).path
            form = self._form()
            member = form.get("member", "")
            parts = [p for p in path.split("/") if p]
            try:
                if len(parts) == 3 and parts[0] == "sessions" and parts[2] == "register":
                    status = store.register(int(parts[1]), member)
                    msg = "%s registered as %s." % (member.strip(), status)
                    self._send(200, render_sessions(store, member, message=msg))
                elif len(parts) == 3 and parts[0] == "sessions" and parts[2] == "cancel":
                    res = store.cancel(int(parts[1]), member)
                    msg = "%s cancelled (%s)." % (member.strip(), res["cancelled_status"])
                    if res["promoted"]:
                        msg += " %s was promoted from the waiting list to confirmed." % res["promoted"]
                    self._send(200, render_sessions(store, member, message=msg))
                elif len(parts) == 3 and parts[0] == "organizer" and parts[2] == "checkin":
                    store.check_in(int(parts[1]), member)
                    self._send(200, render_organizer(store, message="%s checked in." % member.strip()))
                else:
                    self._send(404, PAGE.format(title="Not found", body="<p>Page not found.</p>"))
            except RegistrationError as exc:
                if parts and parts[0] == "organizer":
                    self._send(400, render_organizer(store, error=str(exc)))
                else:
                    self._send(400, render_sessions(store, member, error=str(exc)))
            except ValueError:
                self._send(404, PAGE.format(title="Not found", body="<p>Page not found.</p>"))

    return Handler


def create_server(db_path=DEFAULT_DB, host="127.0.0.1", port=8000):
    store = WorkshopStore(db_path)
    return ThreadingHTTPServer((host, port), make_handler(store))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Offline workshop registration application")
    parser.add_argument("--db", default=DEFAULT_DB, help="SQLite database path (default: %(default)s)")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)
    server = create_server(args.db, args.host, args.port)
    print("Workshop registration running at http://%s:%d/ (database: %s)" % (args.host, args.port, args.db))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
