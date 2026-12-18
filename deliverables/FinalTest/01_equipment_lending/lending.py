"""Offline equipment lending service backed by SQLite (standard library only)."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

LOAN_DAYS = 7
MAX_ITEMS_PER_MEMBER = 2

STATUS_AVAILABLE = "available"
STATUS_ON_LOAN = "on_loan"
STATUS_MAINTENANCE = "maintenance"

SEED_ITEMS = [
    ("CAM-001", "Camera", "DSLR camera body", STATUS_AVAILABLE),
    ("CAM-002", "Camera", "Compact camera", STATUS_AVAILABLE),
    ("MIC-001", "Microphone", "Handheld microphone", STATUS_AVAILABLE),
    ("MIC-002", "Microphone", "Lavalier microphone kit", STATUS_AVAILABLE),
    ("PRO-001", "Projector", "Portable projector", STATUS_AVAILABLE),
    ("PRO-002", "Projector", "Large hall projector", STATUS_AVAILABLE),
    ("LGT-001", "Lighting", "LED panel light", STATUS_AVAILABLE),
    ("TRP-001", "Tripod", "Camera tripod", STATUS_AVAILABLE),
    ("SPK-001", "Speaker", "Portable PA speaker", STATUS_AVAILABLE),
    ("CBL-001", "Cable", "HDMI cable set", STATUS_AVAILABLE),
]


class LendingError(Exception):
    """Raised when a lending rule rejects an operation."""


@dataclass(frozen=True)
class Item:
    item_id: str
    category: str
    label: str
    status: str


@dataclass(frozen=True)
class Loan:
    loan_id: int
    item_id: str
    member: str
    borrowed_on: date
    due_on: date
    returned_on: date | None

    def is_overdue(self, today: date) -> bool:
        return self.returned_on is None and self.due_on < today


class LendingService:
    """SQLite-backed lending rules: borrow, return, maintenance, reporting."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = str(db_path)
        self._conn = sqlite3.connect(self.db_path)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._create_schema()
        self._seed()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "LendingService":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _create_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS items (
                item_id TEXT PRIMARY KEY,
                category TEXT NOT NULL,
                label TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('available','on_loan','maintenance'))
            );
            CREATE TABLE IF NOT EXISTS loans (
                loan_id INTEGER PRIMARY KEY AUTOINCREMENT,
                item_id TEXT NOT NULL REFERENCES items(item_id),
                member TEXT NOT NULL,
                borrowed_on TEXT NOT NULL,
                due_on TEXT NOT NULL,
                returned_on TEXT
            );
            """
        )
        self._conn.commit()

    def _seed(self) -> None:
        count = self._conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        if count:
            return
        self._conn.executemany(
            "INSERT INTO items (item_id, category, label, status) VALUES (?, ?, ?, ?)",
            SEED_ITEMS,
        )
        self._conn.commit()

    # ---- queries -------------------------------------------------------
    def list_items(self) -> list[Item]:
        rows = self._conn.execute(
            "SELECT item_id, category, label, status FROM items ORDER BY item_id"
        ).fetchall()
        return [Item(r["item_id"], r["category"], r["label"], r["status"]) for r in rows]

    def available_items(self) -> list[Item]:
        return [i for i in self.list_items() if i.status == STATUS_AVAILABLE]

    def get_item(self, item_id: str) -> Item:
        row = self._conn.execute(
            "SELECT item_id, category, label, status FROM items WHERE item_id = ?",
            (item_id,),
        ).fetchone()
        if row is None:
            raise LendingError(f"Unknown item: {item_id}")
        return Item(row["item_id"], row["category"], row["label"], row["status"])

    def outstanding_loans(self) -> list[Loan]:
        rows = self._conn.execute(
            "SELECT loan_id, item_id, member, borrowed_on, due_on, returned_on "
            "FROM loans WHERE returned_on IS NULL ORDER BY due_on, loan_id"
        ).fetchall()
        return [self._row_to_loan(r) for r in rows]

    def overdue_loans(self, today: date | None = None) -> list[Loan]:
        today = today or date.today()
        return [loan for loan in self.outstanding_loans() if loan.is_overdue(today)]

    def member_loans(self, member: str) -> list[Loan]:
        rows = self._conn.execute(
            "SELECT loan_id, item_id, member, borrowed_on, due_on, returned_on "
            "FROM loans WHERE member = ? AND returned_on IS NULL ORDER BY loan_id",
            (member,),
        ).fetchall()
        return [self._row_to_loan(r) for r in rows]

    @staticmethod
    def _row_to_loan(row: sqlite3.Row) -> Loan:
        return Loan(
            loan_id=row["loan_id"],
            item_id=row["item_id"],
            member=row["member"],
            borrowed_on=date.fromisoformat(row["borrowed_on"]),
            due_on=date.fromisoformat(row["due_on"]),
            returned_on=date.fromisoformat(row["returned_on"]) if row["returned_on"] else None,
        )

    # ---- commands ------------------------------------------------------
    def borrow(self, member: str, item_id: str, today: date | None = None) -> Loan:
        member = (member or "").strip()
        if not member:
            raise LendingError("A member name is required to borrow an item.")
        today = today or date.today()
        item = self.get_item(item_id)
        if item.status == STATUS_MAINTENANCE:
            raise LendingError(f"Item {item_id} is under maintenance and cannot be borrowed.")
        if item.status != STATUS_AVAILABLE:
            raise LendingError(f"Item {item_id} is not available (status: {item.status}).")
        held = self.member_loans(member)
        if len(held) >= MAX_ITEMS_PER_MEMBER:
            raise LendingError(
                f"{member} already holds {len(held)} items; the limit is {MAX_ITEMS_PER_MEMBER}."
            )
        due = today + timedelta(days=LOAN_DAYS)
        cur = self._conn.execute(
            "INSERT INTO loans (item_id, member, borrowed_on, due_on) VALUES (?, ?, ?, ?)",
            (item_id, member, today.isoformat(), due.isoformat()),
        )
        self._conn.execute(
            "UPDATE items SET status = ? WHERE item_id = ?", (STATUS_ON_LOAN, item_id)
        )
        self._conn.commit()
        return Loan(cur.lastrowid, item_id, member, today, due, None)

    def return_item(self, loan_id: int, today: date | None = None) -> Loan:
        today = today or date.today()
        row = self._conn.execute(
            "SELECT loan_id, item_id, member, borrowed_on, due_on, returned_on "
            "FROM loans WHERE loan_id = ?",
            (loan_id,),
        ).fetchone()
        if row is None:
            raise LendingError(f"Unknown loan: {loan_id}")
        if row["returned_on"] is not None:
            raise LendingError(f"Loan {loan_id} was already returned.")
        self._conn.execute(
            "UPDATE loans SET returned_on = ? WHERE loan_id = ?", (today.isoformat(), loan_id)
        )
        self._conn.execute(
            "UPDATE items SET status = ? WHERE item_id = ?", (STATUS_AVAILABLE, row["item_id"])
        )
        self._conn.commit()
        return self._row_to_loan(
            self._conn.execute(
                "SELECT loan_id, item_id, member, borrowed_on, due_on, returned_on "
                "FROM loans WHERE loan_id = ?",
                (loan_id,),
            ).fetchone()
        )

    def mark_maintenance(self, item_id: str) -> Item:
        item = self.get_item(item_id)
        if item.status == STATUS_ON_LOAN:
            raise LendingError(f"Item {item_id} is on loan; record its return first.")
        self._conn.execute(
            "UPDATE items SET status = ? WHERE item_id = ?", (STATUS_MAINTENANCE, item_id)
        )
        self._conn.commit()
        return self.get_item(item_id)

    def clear_maintenance(self, item_id: str) -> Item:
        item = self.get_item(item_id)
        if item.status != STATUS_MAINTENANCE:
            raise LendingError(f"Item {item_id} is not under maintenance.")
        self._conn.execute(
            "UPDATE items SET status = ? WHERE item_id = ?", (STATUS_AVAILABLE, item_id)
        )
        self._conn.commit()
        return self.get_item(item_id)
