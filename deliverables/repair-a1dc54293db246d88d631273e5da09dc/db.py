"""SQLite persistence layer for the workshop registration app (stdlib only)."""

import os
import sqlite3

DEFAULT_DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "workshops.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    capacity INTEGER NOT NULL,
    description TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS registrations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES sessions(id),
    member TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('confirmed', 'waiting')),
    position INTEGER NOT NULL,
    checked_in INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (session_id, member)
);
"""

SEED_SESSIONS = [
    ("Session A: Intro to Python", 3, "A friendly beginner workshop on Python basics."),
    ("Session B: Data with SQLite", 2, "Hands-on session on storing data with SQLite."),
    ("Session C: Web Basics (FULL)", 2, "Mock session already full, with a waiting list."),
]

SEED_REGISTRATIONS = {
    "Session A: Intro to Python": [("alice", "confirmed"), ("bob", "confirmed")],
    "Session B: Data with SQLite": [("carol", "confirmed")],
    "Session C: Web Basics (FULL)": [
        ("dave", "confirmed"),
        ("erin", "confirmed"),
        ("frank", "waiting"),
        ("grace", "waiting"),
    ],
}


class RegistrationError(Exception):
    """Raised for rule violations (duplicate registration, unknown member, etc.)."""


class WorkshopDB:
    def __init__(self, path=None):
        self.path = path or DEFAULT_DB_PATH
        self._conn = None

    # -- connection handling -------------------------------------------------
    def connect(self):
        if self._conn is None:
            self._conn = sqlite3.connect(self.path)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA foreign_keys = ON")
            self._conn.executescript(SCHEMA)
            self._conn.commit()
        return self._conn

    def close(self):
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, *exc):
        self.close()

    # -- seeding -------------------------------------------------------------
    def seed_if_empty(self):
        conn = self.connect()
        count = conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
        if count:
            return False
        for title, capacity, description in SEED_SESSIONS:
            cur = conn.execute(
                "INSERT INTO sessions (title, capacity, description) VALUES (?, ?, ?)",
                (title, capacity, description),
            )
            sid = cur.lastrowid
            for member, status in SEED_REGISTRATIONS[title]:
                self._insert_registration(conn, sid, member, status)
        conn.commit()
        return True

    # -- helpers -------------------------------------------------------------
    def _insert_registration(self, conn, session_id, member, status):
        if status == "confirmed":
            position = self._next_confirmed_position(conn, session_id)
        else:
            position = self._next_waiting_position(conn, session_id)
        conn.execute(
            "INSERT INTO registrations (session_id, member, status, position) "
            "VALUES (?, ?, ?, ?)",
            (session_id, member, status, position),
        )

    @staticmethod
    def _next_confirmed_position(conn, session_id):
        row = conn.execute(
            "SELECT COALESCE(MAX(position), 0) FROM registrations "
            "WHERE session_id = ? AND status = 'confirmed'",
            (session_id,),
        ).fetchone()
        return row[0] + 1

    @staticmethod
    def _next_waiting_position(conn, session_id):
        row = conn.execute(
            "SELECT COALESCE(MAX(position), 0) FROM registrations "
            "WHERE session_id = ? AND status = 'waiting'",
            (session_id,),
        ).fetchone()
        return row[0] + 1

    # -- queries -------------------------------------------------------------
    def list_sessions(self):
        conn = self.connect()
        rows = conn.execute("SELECT * FROM sessions ORDER BY id").fetchall()
        result = []
        for row in rows:
            confirmed = conn.execute(
                "SELECT COUNT(*) FROM registrations WHERE session_id = ? AND status = 'confirmed'",
                (row["id"],),
            ).fetchone()[0]
            waiting = conn.execute(
                "SELECT COUNT(*) FROM registrations WHERE session_id = ? AND status = 'waiting'",
                (row["id"],),
            ).fetchone()[0]
            result.append(
                {
                    "id": row["id"],
                    "title": row["title"],
                    "capacity": row["capacity"],
                    "description": row["description"],
                    "confirmed": confirmed,
                    "waiting": waiting,
                    "full": confirmed >= row["capacity"],
                }
            )
        return result

    def get_session(self, session_id):
        conn = self.connect()
        row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
        if row is None:
            return None
        return {
            "id": row["id"],
            "title": row["title"],
            "capacity": row["capacity"],
            "description": row["description"],
        }

    def participants(self, session_id):
        """Return confirmed and waiting lists, each ordered by position."""
        conn = self.connect()
        confirmed = conn.execute(
            "SELECT member, position, checked_in FROM registrations "
            "WHERE session_id = ? AND status = 'confirmed' ORDER BY position",
            (session_id,),
        ).fetchall()
        waiting = conn.execute(
            "SELECT member, position FROM registrations "
            "WHERE session_id = ? AND status = 'waiting' ORDER BY position",
            (session_id,),
        ).fetchall()
        return {
            "confirmed": [
                {"member": r["member"], "position": r["position"], "checked_in": bool(r["checked_in"])}
                for r in confirmed
            ],
            "waiting": [{"member": r["member"], "position": r["position"]} for r in waiting],
        }

    def member_status(self, session_id, member):
        conn = self.connect()
        row = conn.execute(
            "SELECT status, position, checked_in FROM registrations "
            "WHERE session_id = ? AND member = ?",
            (session_id, member),
        ).fetchone()
        if row is None:
            return None
        return {"status": row["status"], "position": row["position"], "checked_in": bool(row["checked_in"])}

    # -- mutations -----------------------------------------------------------
    def register(self, session_id, member):
        member = (member or "").strip()
        if not member:
            raise RegistrationError("Member name is required.")
        conn = self.connect()
        session = self.get_session(session_id)
        if session is None:
            raise RegistrationError("Session not found.")
        existing = conn.execute(
            "SELECT status FROM registrations WHERE session_id = ? AND member = ?",
            (session_id, member),
        ).fetchone()
        if existing is not None:
            raise RegistrationError(
                "Member '%s' is already registered for this session (status: %s). "
                "Duplicate registration rejected." % (member, existing["status"])
            )
        confirmed = conn.execute(
            "SELECT COUNT(*) FROM registrations WHERE session_id = ? AND status = 'confirmed'",
            (session_id,),
        ).fetchone()[0]
        status = "confirmed" if confirmed < session["capacity"] else "waiting"
        self._insert_registration(conn, session_id, member, status)
        conn.commit()
        return self.member_status(session_id, member)

    def cancel(self, session_id, member):
        conn = self.connect()
        row = conn.execute(
            "SELECT id, status FROM registrations WHERE session_id = ? AND member = ?",
            (session_id, member),
        ).fetchone()
        if row is None:
            raise RegistrationError("Member '%s' is not registered for this session." % member)
        was_confirmed = row["status"] == "confirmed"
        conn.execute("DELETE FROM registrations WHERE id = ?", (row["id"],))
        promoted = None
        if was_confirmed:
            next_waiting = conn.execute(
                "SELECT id, member FROM registrations WHERE session_id = ? AND status = 'waiting' "
                "ORDER BY position LIMIT 1",
                (session_id,),
            ).fetchone()
            if next_waiting is not None:
                conn.execute(
                    "UPDATE registrations SET status = 'confirmed', position = ? WHERE id = ?",
                    (self._next_confirmed_position(conn, session_id), next_waiting["id"]),
                )
                promoted = next_waiting["member"]
        conn.commit()
        return {"cancelled": member, "was_confirmed": was_confirmed, "promoted": promoted}

    def check_in(self, session_id, member):
        conn = self.connect()
        row = conn.execute(
            "SELECT id, status FROM registrations WHERE session_id = ? AND member = ?",
            (session_id, member),
        ).fetchone()
        if row is None:
            raise RegistrationError("Member '%s' is not registered for this session." % member)
        if row["status"] != "confirmed":
            raise RegistrationError("Only confirmed participants can be checked in.")
        conn.execute("UPDATE registrations SET checked_in = 1 WHERE id = ?", (row["id"],))
        conn.commit()
        return self.member_status(session_id, member)
