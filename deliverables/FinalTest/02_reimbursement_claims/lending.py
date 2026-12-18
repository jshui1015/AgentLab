"""Reimbursement domain logic and SQLite persistence (standard library only)."""
import os
import sqlite3
from datetime import date

BUDGET_HKD = 5000
MAX_WAITING = 3
CATEGORIES = ("Travel", "Materials", "Food", "Venue", "Other")
STATUSES = ("waiting", "approved", "rejected", "paid")

MOCK_MEMBERS = (
    ("M1", "Mock Member Alice (MOCK DATA)", True),
    ("M2", "Mock Member Ben (MOCK DATA)", True),
    ("M3", "Mock Member Cara (MOCK DATA)", True),
)

# (member_id, amount_hkd, category, expense_date, purpose, status)
MOCK_CLAIMS = (
    ("M1", 1200, "Travel", "2026-01-10", "Mock claim: bus tickets for outreach", "paid"),
    ("M1", 800, "Materials", "2026-01-15", "Mock claim: printing posters", "approved"),
    ("M2", 600, "Food", "2026-01-18", "Mock claim: snacks for workshop", "waiting"),
    ("M2", 450, "Venue", "2026-01-20", "Mock claim: room booking", "waiting"),
    ("M3", 300, "Other", "2026-01-22", "Mock claim: stationery", "rejected"),
    ("M3", 250, "Materials", "2026-01-25", "Mock claim: tape and markers", "waiting"),
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS members (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    is_mock INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS claims (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    member_id TEXT NOT NULL REFERENCES members(id),
    amount_hkd INTEGER NOT NULL CHECK (amount_hkd > 0),
    category TEXT NOT NULL,
    expense_date TEXT NOT NULL,
    purpose TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('waiting','approved','rejected','paid')),
    is_mock INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


class RuleError(Exception):
    """Raised when an action violates a reimbursement rule."""


def default_db_path():
    return os.environ.get("REIMBURSEMENT_DB", os.path.join(os.path.dirname(os.path.abspath(__file__)), "reimbursement.db"))


def connect(db_path):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(db_path, seed=True):
    """Create tables and (optionally) seed clearly labelled mock data."""
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA)
        if seed:
            existing = conn.execute("SELECT COUNT(*) FROM members").fetchone()[0]
            if existing == 0:
                conn.executemany("INSERT INTO members (id, name, is_mock) VALUES (?, ?, ?)", MOCK_MEMBERS)
                conn.executemany(
                    "INSERT INTO claims (member_id, amount_hkd, category, expense_date, purpose, status, is_mock) "
                    "VALUES (?, ?, ?, ?, ?, ?, 1)",
                    MOCK_CLAIMS,
                )
        conn.commit()
    finally:
        conn.close()


def list_members(db_path):
    conn = connect(db_path)
    try:
        return [dict(r) for r in conn.execute("SELECT id, name, is_mock FROM members ORDER BY id")]
    finally:
        conn.close()


def get_member(db_path, member_id):
    conn = connect(db_path)
    try:
        row = conn.execute("SELECT id, name, is_mock FROM members WHERE id = ?", (member_id,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def list_claims(db_path, member_id=None, status=None):
    conn = connect(db_path)
    try:
        sql = "SELECT * FROM claims"
        clauses, params = [], []
        if member_id is not None:
            clauses.append("member_id = ?")
            params.append(member_id)
        if status is not None:
            clauses.append("status = ?")
            params.append(status)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY id"
        return [dict(r) for r in conn.execute(sql, params)]
    finally:
        conn.close()


def get_claim(db_path, claim_id):
    conn = connect(db_path)
    try:
        row = conn.execute("SELECT * FROM claims WHERE id = ?", (claim_id,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def budget_summary(db_path):
    conn = connect(db_path)
    try:
        committed = conn.execute(
            "SELECT COALESCE(SUM(amount_hkd), 0) FROM claims WHERE status IN ('approved','paid')"
        ).fetchone()[0]
        waiting = conn.execute(
            "SELECT COALESCE(SUM(amount_hkd), 0) FROM claims WHERE status = 'waiting'"
        ).fetchone()[0]
        return {
            "budget": BUDGET_HKD,
            "committed": committed,
            "remaining": BUDGET_HKD - committed,
            "waiting_total": waiting,
        }
    finally:
        conn.close()


def _parse_amount(raw):
    if isinstance(raw, bool):
        raise RuleError("Amount must be a positive whole number of HKD.")
    if isinstance(raw, int):
        amount = raw
    else:
        text = str(raw).strip()
        if not text.isdigit():
            raise RuleError("Amount must be a positive whole number of HKD (no decimals or symbols).")
        amount = int(text)
    if amount <= 0:
        raise RuleError("Amount must be greater than zero.")
    return amount


def _parse_date(raw):
    text = str(raw).strip()
    try:
        parsed = date.fromisoformat(text)
    except ValueError:
        raise RuleError("Expense date must be a valid date in YYYY-MM-DD format.")
    return parsed.isoformat()


def submit_claim(db_path, member_id, amount, category, expense_date, purpose):
    """Rule 1 + Rule 2: validate fields and enforce the three-waiting-claim cap."""
    amount = _parse_amount(amount)
    category = str(category).strip()
    if category not in CATEGORIES:
        raise RuleError("Category must be one of: " + ", ".join(CATEGORIES) + ".")
    expense_date = _parse_date(expense_date)
    purpose = str(purpose).strip()
    if not purpose:
        raise RuleError("Purpose is required.")
    if len(purpose) > 120:
        raise RuleError("Purpose must be 120 characters or fewer.")

    conn = connect(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        member = conn.execute("SELECT id FROM members WHERE id = ?", (member_id,)).fetchone()
        if member is None:
            conn.rollback()
            raise RuleError("Unknown member.")
        waiting = conn.execute(
            "SELECT COUNT(*) FROM claims WHERE member_id = ? AND status = 'waiting'", (member_id,)
        ).fetchone()[0]
        if waiting >= MAX_WAITING:
            conn.rollback()
            raise RuleError(
                "You already have %d claims waiting for a decision (the maximum is %d). "
                "Wait for the treasurer to decide before submitting another." % (waiting, MAX_WAITING)
            )
        cur = conn.execute(
            "INSERT INTO claims (member_id, amount_hkd, category, expense_date, purpose, status, is_mock) "
            "VALUES (?, ?, ?, ?, ?, 'waiting', 0)",
            (member_id, amount, category, expense_date, purpose),
        )
        conn.commit()
        return cur.lastrowid
    except RuleError:
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def approve_claim(db_path, claim_id):
    """Rule 3 + Rule 4: only waiting claims; block if budget would be exceeded."""
    conn = connect(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        claim = conn.execute("SELECT * FROM claims WHERE id = ?", (claim_id,)).fetchone()
        if claim is None:
            conn.rollback()
            raise RuleError("Claim not found.")
        if claim["status"] != "waiting":
            conn.rollback()
            raise RuleError(
                "Only waiting claims can be approved; this claim is already %s." % claim["status"]
            )
        committed = conn.execute(
            "SELECT COALESCE(SUM(amount_hkd), 0) FROM claims WHERE status IN ('approved','paid')"
        ).fetchone()[0]
        if committed + claim["amount_hkd"] > BUDGET_HKD:
            conn.rollback()
            remaining = BUDGET_HKD - committed
            raise RuleError(
                "Budget warning: approving HKD %d would bring approved plus paid claims to HKD %d, "
                "exceeding the HKD %d semester budget (only HKD %d remaining). The claim stays waiting."
                % (claim["amount_hkd"], committed + claim["amount_hkd"], BUDGET_HKD, remaining)
            )
        conn.execute("UPDATE claims SET status = 'approved' WHERE id = ?", (claim_id,))
        conn.commit()
    except RuleError:
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def reject_claim(db_path, claim_id):
    """Rule 3: only waiting claims can be rejected."""
    conn = connect(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        claim = conn.execute("SELECT * FROM claims WHERE id = ?", (claim_id,)).fetchone()
        if claim is None:
            conn.rollback()
            raise RuleError("Claim not found.")
        if claim["status"] != "waiting":
            conn.rollback()
            raise RuleError(
                "Only waiting claims can be rejected; this claim is already %s." % claim["status"]
            )
        conn.execute("UPDATE claims SET status = 'rejected' WHERE id = ?", (claim_id,))
        conn.commit()
    except RuleError:
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def mark_paid(db_path, claim_id):
    """Rule 3: only approved claims can be marked paid; paid claims are immutable."""
    conn = connect(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        claim = conn.execute("SELECT * FROM claims WHERE id = ?", (claim_id,)).fetchone()
        if claim is None:
            conn.rollback()
            raise RuleError("Claim not found.")
        if claim["status"] == "paid":
            conn.rollback()
            raise RuleError("This claim is already paid and cannot be paid or approved again.")
        if claim["status"] != "approved":
            conn.rollback()
            raise RuleError(
                "Only approved claims can be marked as paid; this claim is %s." % claim["status"]
            )
        conn.execute("UPDATE claims SET status = 'paid' WHERE id = ?", (claim_id,))
        conn.commit()
    except RuleError:
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
