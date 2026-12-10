from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

import aiosqlite

from app.parser import Recurrence

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id    INTEGER PRIMARY KEY,
    timezone   TEXT    NOT NULL,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS reminders (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       INTEGER NOT NULL,
    chat_id       INTEGER NOT NULL,
    text          TEXT    NOT NULL,
    next_run_at   INTEGER NOT NULL,
    repeat_kind   TEXT,
    repeat_days   TEXT,
    repeat_hour   INTEGER,
    repeat_minute INTEGER,
    status        TEXT    NOT NULL DEFAULT 'active',
    attempts      INTEGER NOT NULL DEFAULT 0,
    locked_until  INTEGER,
    created_at    INTEGER NOT NULL,
    updated_at    INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_reminders_due ON reminders (status, next_run_at);
CREATE INDEX IF NOT EXISTS idx_reminders_owner ON reminders (user_id, status, next_run_at);
"""

ACTIVE = "active"
DONE = "done"
DELETED = "deleted"
FAILED = "failed"


@dataclass(slots=True, frozen=True)
class Reminder:
    id: int
    user_id: int
    chat_id: int
    text: str
    next_run_at: int
    status: str
    attempts: int
    created_at: int
    repeat_kind: str | None = None
    repeat_days: tuple[int, ...] = ()
    repeat_hour: int | None = None
    repeat_minute: int | None = None

    @property
    def recurrence(self) -> Recurrence | None:
        if self.repeat_kind is None or self.repeat_hour is None:
            return None
        return Recurrence(
            kind=self.repeat_kind,  # type: ignore[arg-type]
            days=self.repeat_days,
            hour=self.repeat_hour,
            minute=self.repeat_minute or 0,
        )


def _row_to_reminder(row: aiosqlite.Row) -> Reminder:
    days = tuple(int(part) for part in (row["repeat_days"] or "").split(",") if part != "")
    return Reminder(
        id=row["id"],
        user_id=row["user_id"],
        chat_id=row["chat_id"],
        text=row["text"],
        next_run_at=row["next_run_at"],
        status=row["status"],
        attempts=row["attempts"],
        created_at=row["created_at"],
        repeat_kind=row["repeat_kind"],
        repeat_days=days,
        repeat_hour=row["repeat_hour"],
        repeat_minute=row["repeat_minute"],
    )


class Database:
    def __init__(self, path: Path | str) -> None:
        self._path = Path(path)
        self._conn: aiosqlite.Connection | None = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("database is not connected")
        return self._conn

    async def connect(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(self._path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA journal_mode = WAL")
        await self._conn.execute("PRAGMA synchronous = NORMAL")
        await self._conn.execute("PRAGMA busy_timeout = 5000")
        await self._conn.execute("PRAGMA foreign_keys = ON")
        await self._conn.executescript(SCHEMA)
        await self._conn.commit()

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    async def __aenter__(self) -> Database:
        await self.connect()
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()

    # --- users -------------------------------------------------------------

    async def ensure_user(self, user_id: int, timezone: str) -> str:
        await self.conn.execute(
            "INSERT INTO users (user_id, timezone, created_at) VALUES (?, ?, ?) "
            "ON CONFLICT (user_id) DO NOTHING",
            (user_id, timezone, int(time.time())),
        )
        await self.conn.commit()
        return await self.get_timezone(user_id) or timezone

    async def get_timezone(self, user_id: int) -> str | None:
        cursor = await self.conn.execute("SELECT timezone FROM users WHERE user_id = ?", (user_id,))
        row = await cursor.fetchone()
        await cursor.close()
        return row["timezone"] if row else None

    async def set_timezone(self, user_id: int, timezone: str) -> None:
        await self.conn.execute(
            "INSERT INTO users (user_id, timezone, created_at) VALUES (?, ?, ?) "
            "ON CONFLICT (user_id) DO UPDATE SET timezone = excluded.timezone",
            (user_id, timezone, int(time.time())),
        )
        await self.conn.commit()

    # --- reminders ---------------------------------------------------------

    async def add_reminder(
        self,
        *,
        user_id: int,
        chat_id: int,
        text: str,
        next_run_at: int,
        repeat: Recurrence | None = None,
    ) -> int:
        now = int(time.time())
        days = ",".join(str(day) for day in repeat.days) if repeat else None
        cursor = await self.conn.execute(
            "INSERT INTO reminders (user_id, chat_id, text, next_run_at, repeat_kind, "
            "repeat_days, repeat_hour, repeat_minute, status, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                user_id,
                chat_id,
                text,
                next_run_at,
                repeat.kind if repeat else None,
                days,
                repeat.hour if repeat else None,
                repeat.minute if repeat else None,
                ACTIVE,
                now,
                now,
            ),
        )
        await self.conn.commit()
        return int(cursor.lastrowid or 0)

    async def get_reminder(self, reminder_id: int) -> Reminder | None:
        cursor = await self.conn.execute("SELECT * FROM reminders WHERE id = ?", (reminder_id,))
        row = await cursor.fetchone()
        await cursor.close()
        return _row_to_reminder(row) if row else None

    async def user_reminders(self, user_id: int, limit: int = 10) -> list[Reminder]:
        cursor = await self.conn.execute(
            "SELECT * FROM reminders WHERE user_id = ? AND status = ? ORDER BY next_run_at LIMIT ?",
            (user_id, ACTIVE, limit),
        )
        rows = await cursor.fetchall()
        await cursor.close()
        return [_row_to_reminder(row) for row in rows]

    async def user_reminder_count(self, user_id: int) -> int:
        cursor = await self.conn.execute(
            "SELECT COUNT(*) AS total FROM reminders WHERE user_id = ? AND status = ?",
            (user_id, ACTIVE),
        )
        row = await cursor.fetchone()
        await cursor.close()
        return int(row["total"]) if row else 0

    async def soft_delete(self, reminder_id: int, user_id: int) -> bool:
        cursor = await self.conn.execute(
            "UPDATE reminders SET status = ?, updated_at = ? "
            "WHERE id = ? AND user_id = ? AND status = ?",
            (DELETED, int(time.time()), reminder_id, user_id, ACTIVE),
        )
        await self.conn.commit()
        return cursor.rowcount > 0

    async def reschedule(self, reminder_id: int, next_run_at: int) -> None:
        await self.conn.execute(
            "UPDATE reminders SET next_run_at = ?, locked_until = NULL, attempts = 0, "
            "status = ?, updated_at = ? WHERE id = ?",
            (next_run_at, ACTIVE, int(time.time()), reminder_id),
        )
        await self.conn.commit()

    async def set_recurrence(self, reminder_id: int, recurrence: Recurrence | None) -> None:
        days = ",".join(str(day) for day in recurrence.days) if recurrence else None
        await self.conn.execute(
            "UPDATE reminders SET repeat_kind = ?, repeat_days = ?, repeat_hour = ?, "
            "repeat_minute = ?, updated_at = ? WHERE id = ?",
            (
                recurrence.kind if recurrence else None,
                days,
                recurrence.hour if recurrence else None,
                recurrence.minute if recurrence else None,
                int(time.time()),
                reminder_id,
            ),
        )
        await self.conn.commit()

    async def complete(self, reminder_id: int) -> None:
        await self.conn.execute(
            "UPDATE reminders SET status = ?, locked_until = NULL, updated_at = ? WHERE id = ?",
            (DONE, int(time.time()), reminder_id),
        )
        await self.conn.commit()

    async def fail(self, reminder_id: int, retry_at: int | None) -> None:
        if retry_at is None:
            await self.conn.execute(
                "UPDATE reminders SET status = ?, locked_until = NULL, updated_at = ? WHERE id = ?",
                (FAILED, int(time.time()), reminder_id),
            )
        else:
            await self.conn.execute(
                "UPDATE reminders SET next_run_at = ?, attempts = attempts + 1, "
                "locked_until = NULL, updated_at = ? WHERE id = ?",
                (retry_at, int(time.time()), reminder_id),
            )
        await self.conn.commit()

    async def claim_due(
        self, now: int, *, limit: int = 50, lock_seconds: int = 120
    ) -> list[Reminder]:
        """Take reminders that are due right now and lock them for delivery."""
        cursor = await self.conn.execute(
            "SELECT * FROM reminders WHERE status = ? AND next_run_at <= ? "
            "AND (locked_until IS NULL OR locked_until < ?) "
            "ORDER BY next_run_at LIMIT ?",
            (ACTIVE, now, now, limit),
        )
        rows = await cursor.fetchall()
        await cursor.close()
        if not rows:
            return []
        reminders = [_row_to_reminder(row) for row in rows]
        await self.conn.executemany(
            "UPDATE reminders SET locked_until = ? WHERE id = ?",
            [(now + lock_seconds, reminder.id) for reminder in reminders],
        )
        await self.conn.commit()
        return reminders

    async def next_pending_at(self) -> int | None:
        cursor = await self.conn.execute(
            "SELECT MIN(next_run_at) AS nearest FROM reminders WHERE status = ?", (ACTIVE,)
        )
        row = await cursor.fetchone()
        await cursor.close()
        return int(row["nearest"]) if row and row["nearest"] is not None else None

    async def purge_old(self, older_than: int) -> int:
        cursor = await self.conn.execute(
            "DELETE FROM reminders WHERE status != ? AND updated_at < ?",
            (ACTIVE, older_than),
        )
        await self.conn.commit()
        return cursor.rowcount or 0
