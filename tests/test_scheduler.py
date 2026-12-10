from __future__ import annotations

import time
from datetime import datetime

from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter
from aiogram.methods import SendMessage
from app.db import Database
from app.parser import Recurrence
from app.scheduler import Scheduler
from app.timeutil import get_zone


class FakeBot:
    def __init__(self, error: Exception | None = None) -> None:
        self.sent: list[dict] = []
        self.error = error

    async def send_message(self, chat_id: int, text: str, reply_markup=None) -> None:
        if self.error is not None:
            raise self.error
        self.sent.append({"chat_id": chat_id, "text": text, "markup": reply_markup})


async def test_delivers_due_reminder_once(db: Database, settings) -> None:
    bot = FakeBot()
    scheduler = Scheduler(bot, db, settings)  # type: ignore[arg-type]
    now = int(time.time())
    reminder_id = await db.add_reminder(
        user_id=1, chat_id=99, text="Проверить деплой", next_run_at=now - 2
    )

    await scheduler.tick(now)
    assert len(bot.sent) == 1
    assert bot.sent[0]["chat_id"] == 99
    assert "Проверить деплой" in bot.sent[0]["text"]
    assert bot.sent[0]["markup"] is not None

    reminder = await db.get_reminder(reminder_id)
    assert reminder is not None
    assert reminder.status == "done"

    await scheduler.tick(now + 1)
    assert len(bot.sent) == 1


async def test_repeating_reminder_reschedules_itself(db: Database, settings) -> None:
    bot = FakeBot()
    scheduler = Scheduler(bot, db, settings)  # type: ignore[arg-type]
    now = int(time.time())
    reminder_id = await db.add_reminder(
        user_id=1,
        chat_id=99,
        text="Стендап",
        next_run_at=now - 5,
        repeat=Recurrence(kind="daily", hour=9, minute=0),
    )

    await scheduler.tick(now)
    reminder = await db.get_reminder(reminder_id)
    assert reminder is not None
    assert reminder.status == "active"
    assert reminder.next_run_at > now
    assert len(bot.sent) == 1

    await scheduler.tick(now + 1)
    assert len(bot.sent) == 1


async def test_network_error_schedules_retry(db: Database, settings) -> None:
    bot = FakeBot(error=RuntimeError("network is down"))
    scheduler = Scheduler(bot, db, settings)  # type: ignore[arg-type]
    now = int(time.time())
    reminder_id = await db.add_reminder(
        user_id=1, chat_id=99, text="Дозвониться", next_run_at=now - 2
    )

    await scheduler.tick(now)
    reminder = await db.get_reminder(reminder_id)
    assert reminder is not None
    assert reminder.status == "active"
    assert reminder.attempts == 1
    assert reminder.next_run_at >= now + 55


async def test_forbidden_marks_reminder_failed(db: Database, settings) -> None:
    error = TelegramForbiddenError(
        method=SendMessage(chat_id=99, text="x"), message="bot was blocked"
    )
    bot = FakeBot(error=error)
    scheduler = Scheduler(bot, db, settings)  # type: ignore[arg-type]
    now = int(time.time())
    reminder_id = await db.add_reminder(
        user_id=1, chat_id=99, text="Дозвониться", next_run_at=now - 2
    )

    await scheduler.tick(now)
    reminder = await db.get_reminder(reminder_id)
    assert reminder is not None
    assert reminder.status == "failed"


async def test_rate_limit_uses_retry_after(db: Database, settings) -> None:
    error = TelegramRetryAfter(
        method=SendMessage(chat_id=99, text="x"), message="too many", retry_after=30
    )
    bot = FakeBot(error=error)
    scheduler = Scheduler(bot, db, settings)  # type: ignore[arg-type]
    now = int(time.time())
    reminder_id = await db.add_reminder(
        user_id=1, chat_id=99, text="Дозвониться", next_run_at=now - 2
    )

    await scheduler.tick(now)
    reminder = await db.get_reminder(reminder_id)
    assert reminder is not None
    assert reminder.next_run_at == now + 30


async def test_late_delivery_is_marked_as_missed(db: Database, settings) -> None:
    bot = FakeBot()
    scheduler = Scheduler(bot, db, settings)  # type: ignore[arg-type]
    now = int(time.time())
    await db.add_reminder(user_id=1, chat_id=99, text="Позвонить", next_run_at=now - 7200)

    await scheduler.tick(now)
    assert "офлайн" in bot.sent[0]["text"]


async def test_alert_uses_user_timezone(db: Database, settings) -> None:
    bot = FakeBot()
    scheduler = Scheduler(bot, db, settings)  # type: ignore[arg-type]
    moment = datetime(2026, 12, 10, 4, 0, tzinfo=get_zone("UTC"))
    stamp = int(moment.timestamp())
    await db.set_timezone(1, "Asia/Almaty")
    await db.add_reminder(user_id=1, chat_id=99, text="Созвон", next_run_at=stamp)

    await scheduler.tick(stamp + 1)
    assert "09:00" in bot.sent[0]["text"]
