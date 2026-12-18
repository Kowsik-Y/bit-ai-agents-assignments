"""Long-term memory in SQLite: tickets, leave requests and escalations."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets (
    ticket_id TEXT PRIMARY KEY,
    student_id TEXT NOT NULL,
    category TEXT NOT NULL,
    department TEXT NOT NULL,
    summary TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS leave_requests (
    request_id TEXT PRIMARY KEY,
    student_id TEXT NOT NULL,
    from_date TEXT NOT NULL,
    to_date TEXT NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'submitted',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS escalations (
    escalation_id TEXT PRIMARY KEY,
    student_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    summary TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


class MemoryStore:
    def __init__(self, path: str = ":memory:") -> None:
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    def _next_id(self, table: str, prefix: str) -> str:
        count = self.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        return f"{prefix}-{count + 1:04d}"

    def create_ticket(
        self, student_id: str, category: str, department: str, summary: str
    ) -> dict[str, Any]:
        ticket_id = self._next_id("tickets", "TCK")
        created_at = _now()
        with self.conn:
            self.conn.execute(
                "INSERT INTO tickets (ticket_id, student_id, category, department, summary, "
                "status, created_at) VALUES (?, ?, ?, ?, ?, 'open', ?)",
                (ticket_id, student_id, category, department, summary, created_at),
            )
        return self.get_ticket(ticket_id) or {}

    def get_ticket(self, ticket_id: str) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT * FROM tickets WHERE ticket_id = ?", (ticket_id,)
        ).fetchone()
        return dict(row) if row else None

    def tickets_for(self, student_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM tickets WHERE student_id = ? ORDER BY created_at, ticket_id",
            (student_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    def recent_tickets(self, student_id: str, limit: int = 3) -> list[dict[str, Any]]:
        """Most recent tickets first, used to give the agent long-term context."""
        rows = self.conn.execute(
            "SELECT * FROM tickets WHERE student_id = ? "
            "ORDER BY created_at DESC, ticket_id DESC LIMIT ?",
            (student_id, limit),
        ).fetchall()
        return [dict(r) for r in rows]

    def create_leave_request(
        self, student_id: str, from_date: str, to_date: str, reason: str
    ) -> dict[str, Any]:
        request_id = self._next_id("leave_requests", "LV")
        with self.conn:
            self.conn.execute(
                "INSERT INTO leave_requests (request_id, student_id, from_date, to_date, reason, "
                "status, created_at) VALUES (?, ?, ?, ?, ?, 'submitted', ?)",
                (request_id, student_id, from_date, to_date, reason, _now()),
            )
        row = self.conn.execute(
            "SELECT * FROM leave_requests WHERE request_id = ?", (request_id,)
        ).fetchone()
        return dict(row)

    def leave_requests_for(self, student_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM leave_requests WHERE student_id = ? ORDER BY created_at", (student_id,)
        ).fetchall()
        return [dict(r) for r in rows]

    def create_escalation(self, student_id: str, reason: str, summary: str) -> dict[str, Any]:
        escalation_id = self._next_id("escalations", "ESC")
        with self.conn:
            self.conn.execute(
                "INSERT INTO escalations (escalation_id, student_id, reason, summary, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (escalation_id, student_id, reason, summary, _now()),
            )
        return {"escalation_id": escalation_id, "student_id": student_id, "reason": reason}

    def escalations_for(self, student_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM escalations WHERE student_id = ? ORDER BY created_at", (student_id,)
        ).fetchall()
        return [dict(r) for r in rows]
