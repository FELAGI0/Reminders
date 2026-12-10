from __future__ import annotations

import time

import pytest
from app.db import ACTIVE, DONE, FAILED, Database
from app.parser import Recurrence, make_recurrence, repeat_days


@pytest.fixture
async def db(tmp_path):
    database = Database(tmp_path / "reminders.db")
    await database.connect()
    yield database
    await database.close()


async def test_timezone_roundtrip(db: Database) -> None:
    assert await db.get_timezone(1) is None
    assert await db.ensure_user(1, "Europe/Moscow") == "Europe/Moscow"
    await db.set_timezone(1, "Asia/Almaty")
    assert await db.get_timezone(1) == "Asia/Almaty"
    assert await db.ensure_user(1, "UTC") == "Asia/Almaty"


async def test_add_and_read(db: Database) -> None:
    reminder_id = await db.add_reminder(user_id=1, chat_id=10, text="раз", next_run_at=1000)
    reminder = await db.get_reminder(reminder_id)
    assert reminder is not None
    assert reminder.text == "раз"
    assert reminder.status == ACTIVE
    assert reminder.recurrence is None

    await db.add_reminder(
        user_id=1,
        chat_id=10,
        text="два",
        next_run_at=500,
        repeat=Recurrence(kind="weekly", days=(2,), hour=9, minute=30),
    )
    listed = await db.user_reminders(1)
    assert [item.text for item in listed] == ["два", "раз"]
    assert listed[0].recurrence is not None
    assert listed[0].recurrence.days == (2,)
    assert listed[0].recurrence.minute == 30
    assert await db.user_reminder_count(1) == 2


async def test_soft_delete_respects_owner(db: Database) -> None:
    reminder_id = await db.add_reminder(user_id=1, chat_id=10, text="секрет", next_run_at=1000)
    assert await db.soft_delete(reminder_id, user_id=2) is False
    assert await db.soft_delete(reminder_id, user_id=1) is True
    reminder = await db.get_reminder(reminder_id)
    assert reminder is not None
    assert reminder.status == "deleted"
    assert await db.user_reminders(1) == []


async def test_claim_due_locks_once(db: Database) -> None:
    now = int(time.time())
    await db.add_reminder(user_id=1, chat_id=10, text="пора", next_run_at=now - 5)
    await db.add_reminder(user_id=1, chat_id=10, text="рано", next_run_at=now + 600)

    first = await db.claim_due(now)
    assert [item.text for item in first] == ["пора"]
    assert await db.claim_due(now) == []
    # lock expires and the reminder becomes claimable again
    assert [item.text for item in await db.claim_due(now + 500)] == ["пора"]


async def test_reschedule_and_complete(db: Database) -> None:
    reminder_id = await db.add_reminder(user_id=1, chat_id=10, text="раз", next_run_at=1000)
    await db.reschedule(reminder_id, 2000)
    reminder = await db.get_reminder(reminder_id)
    assert reminder is not None
    assert reminder.next_run_at == 2000
    assert reminder.attempts == 0

    await db.complete(reminder_id)
    reminder = await db.get_reminder(reminder_id)
    assert reminder is not None
    assert reminder.status == DONE


async def test_fail_retries_then_gives_up(db: Database) -> None:
    reminder_id = await db.add_reminder(user_id=1, chat_id=10, text="раз", next_run_at=1000)
    await db.fail(reminder_id, retry_at=1500)
    reminder = await db.get_reminder(reminder_id)
    assert reminder is not None
    assert reminder.attempts == 1
    assert reminder.next_run_at == 1500
    assert reminder.status == ACTIVE

    await db.fail(reminder_id, retry_at=None)
    reminder = await db.get_reminder(reminder_id)
    assert reminder is not None
    assert reminder.status == FAILED


async def test_set_recurrence_roundtrip(db: Database) -> None:
    reminder_id = await db.add_reminder(user_id=1, chat_id=10, text="раз", next_run_at=1000)

    await db.set_recurrence(reminder_id, Recurrence(kind="weekly", days=(1, 3), hour=8, minute=45))
    reminder = await db.get_reminder(reminder_id)
    assert reminder is not None and reminder.recurrence is not None
    assert reminder.recurrence.days == (1, 3)
    assert (reminder.recurrence.hour, reminder.recurrence.minute) == (8, 45)

    await db.set_recurrence(reminder_id, Recurrence(kind="daily", hour=8, minute=45))
    reminder = await db.get_reminder(reminder_id)
    assert reminder is not None and reminder.recurrence is not None
    assert reminder.recurrence.kind == "daily"

    await db.set_recurrence(reminder_id, None)
    reminder = await db.get_reminder(reminder_id)
    assert reminder is not None
    assert reminder.recurrence is None
    assert reminder.next_run_at == 1000


async def test_make_recurrence_normalizes_days() -> None:
    assert make_recurrence((), 9, 0) is None
    daily = make_recurrence(range(7), 9, 0)
    assert daily is not None and daily.kind == "daily"
    weekdays = make_recurrence((4, 0, 2, 1, 3), 9, 0)
    assert weekdays is not None and weekdays.days == (0, 1, 2, 3, 4)
    assert weekdays.describe() == "по будням"
    assert repeat_days(None) == ()
    assert repeat_days(daily) == (0, 1, 2, 3, 4, 5, 6)


async def test_purge_old_keeps_active(db: Database) -> None:
    active_id = await db.add_reminder(user_id=1, chat_id=10, text="живое", next_run_at=1000)
    done_id = await db.add_reminder(user_id=1, chat_id=10, text="старое", next_run_at=1000)
    await db.complete(done_id)

    removed = await db.purge_old(int(time.time()) + 60)
    assert removed == 1
    assert await db.get_reminder(done_id) is None
    assert await db.get_reminder(active_id) is not None
    assert await db.next_pending_at() == 1000
