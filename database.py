"""Small SQLite data access layer for attendance records."""

from __future__ import annotations

import asyncio
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Event:
    id: int
    event_date: date
    poll_message_id: int | None
    created_at: str
    poll_sent: bool
    reminder_sent: bool
    announcement_sent: bool
    start_notification_sent: bool


class Database:
    def __init__(self, path: str | Path = "data/attendance.db") -> None:
        self.path = Path(path)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        connection.execute("PRAGMA journal_mode = WAL")
        return connection

    def _initialize_sync(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_date TEXT NOT NULL UNIQUE,
                    poll_message_id INTEGER,
                    created_at TEXT NOT NULL,
                    poll_sent INTEGER NOT NULL DEFAULT 0,
                    reminder_sent INTEGER NOT NULL DEFAULT 0,
                    announcement_sent INTEGER NOT NULL DEFAULT 0,
                    start_notification_sent INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS attendance (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    status TEXT NOT NULL CHECK (status IN ('yes', 'maybe', 'no')),
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (event_id) REFERENCES events(id) ON DELETE CASCADE,
                    UNIQUE (event_id, user_id)
                );
                CREATE INDEX IF NOT EXISTS idx_attendance_event_id ON attendance(event_id);
                """
            )

    async def initialize(self) -> None:
        await asyncio.to_thread(self._initialize_sync)

    @staticmethod
    def _event_from_row(row: sqlite3.Row) -> Event:
        return Event(
            id=row["id"],
            event_date=date.fromisoformat(row["event_date"]),
            poll_message_id=row["poll_message_id"],
            created_at=row["created_at"],
            poll_sent=bool(row["poll_sent"]),
            reminder_sent=bool(row["reminder_sent"]),
            announcement_sent=bool(row["announcement_sent"]),
            start_notification_sent=bool(row["start_notification_sent"]),
        )

    def _get_event_sync(self, event_date: date) -> Event | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM events WHERE event_date = ?", (event_date.isoformat(),)
            ).fetchone()
        return self._event_from_row(row) if row else None

    async def get_event(self, event_date: date) -> Event | None:
        return await asyncio.to_thread(self._get_event_sync, event_date)

    def _get_event_by_poll_message_sync(self, message_id: int) -> Event | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM events WHERE poll_message_id = ?", (message_id,)
            ).fetchone()
        return self._event_from_row(row) if row else None

    async def get_event_by_poll_message(self, message_id: int) -> Event | None:
        return await asyncio.to_thread(self._get_event_by_poll_message_sync, message_id)

    def _get_or_create_event_sync(self, event_date: date) -> Event:
        created_at = datetime.now(timezone.utc).isoformat()
        with self._connect() as connection:
            connection.execute(
                "INSERT OR IGNORE INTO events (event_date, created_at) VALUES (?, ?)",
                (event_date.isoformat(), created_at),
            )
            row = connection.execute(
                "SELECT * FROM events WHERE event_date = ?", (event_date.isoformat(),)
            ).fetchone()
        assert row is not None
        return self._event_from_row(row)

    async def get_or_create_event(self, event_date: date) -> Event:
        return await asyncio.to_thread(self._get_or_create_event_sync, event_date)

    def _set_poll_message_id_sync(self, event_id: int, message_id: int) -> None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE events SET poll_message_id = ?, poll_sent = 1 WHERE id = ?",
                (message_id, event_id),
            )

    async def set_poll_message_id(self, event_id: int, message_id: int) -> None:
        await asyncio.to_thread(self._set_poll_message_id_sync, event_id, message_id)

    def _claim_action_sync(self, event_id: int, action: str) -> bool:
        columns = {
            "poll": "poll_sent",
            "reminder": "reminder_sent",
            "announcement": "announcement_sent",
            "start": "start_notification_sent",
        }
        column = columns[action]
        with self._connect() as connection:
            cursor = connection.execute(
                f"UPDATE events SET {column} = 1 WHERE id = ? AND {column} = 0",
                (event_id,),
            )
        return cursor.rowcount == 1

    async def claim_action(self, event_id: int, action: str) -> bool:
        return await asyncio.to_thread(self._claim_action_sync, event_id, action)

    def _release_action_sync(self, event_id: int, action: str) -> None:
        columns = {
            "poll": "poll_sent",
            "reminder": "reminder_sent",
            "announcement": "announcement_sent",
            "start": "start_notification_sent",
        }
        with self._connect() as connection:
            connection.execute(
                f"UPDATE events SET {columns[action]} = 0 WHERE id = ?",
                (event_id,),
            )

    async def release_action(self, event_id: int, action: str) -> None:
        await asyncio.to_thread(self._release_action_sync, event_id, action)

    def _upsert_attendance_sync(self, event_id: int, user_id: int, status: str) -> bool:
        if status not in {"yes", "maybe", "no"}:
            raise ValueError(f"不正な出欠ステータスです: {status}")
        updated_at = datetime.now(timezone.utc).isoformat()
        with self._connect() as connection:
            old = connection.execute(
                "SELECT status FROM attendance WHERE event_id = ? AND user_id = ?",
                (event_id, user_id),
            ).fetchone()
            connection.execute(
                """
                INSERT INTO attendance (event_id, user_id, status, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(event_id, user_id) DO UPDATE SET
                    status = excluded.status, updated_at = excluded.updated_at
                """,
                (event_id, user_id, status, updated_at),
            )
        return old is not None

    async def upsert_attendance(self, event_id: int, user_id: int, status: str) -> bool:
        return await asyncio.to_thread(self._upsert_attendance_sync, event_id, user_id, status)

    def _statuses_sync(self, event_id: int) -> dict[int, str]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT user_id, status FROM attendance WHERE event_id = ?", (event_id,)
            ).fetchall()
        return {int(row["user_id"]): str(row["status"]) for row in rows}

    async def statuses(self, event_id: int) -> dict[int, str]:
        return await asyncio.to_thread(self._statuses_sync, event_id)

    def _counts_sync(self, event_id: int) -> dict[str, int]:
        counts: dict[str, int] = {"yes": 0, "maybe": 0, "no": 0}
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT status, COUNT(*) AS count FROM attendance WHERE event_id = ? GROUP BY status",
                (event_id,),
            ).fetchall()
        for row in rows:
            counts[str(row["status"])] = int(row["count"])
        return counts

    async def counts(self, event_id: int) -> dict[str, int]:
        return await asyncio.to_thread(self._counts_sync, event_id)

    def _delete_event_sync(self, event_id: int) -> None:
        with self._connect() as connection:
            connection.execute("DELETE FROM events WHERE id = ?", (event_id,))

    async def delete_event(self, event_id: int) -> None:
        await asyncio.to_thread(self._delete_event_sync, event_id)

