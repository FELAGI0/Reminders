from __future__ import annotations

from app import texts
from tests.conftest import callback_update, message_update


async def test_start(dispatcher, bot, session) -> None:
    await dispatcher.feed_update(bot, message_update("/start"))
    assert session.sent_texts == [texts.START]


async def test_help(dispatcher, bot, session) -> None:
    await dispatcher.feed_update(bot, message_update("/help"))
    assert session.sent_texts == [texts.HELP]


async def test_creates_reminder(dispatcher, bot, db, session) -> None:
    await dispatcher.feed_update(bot, message_update("проверить деплой завтра в 18:30"))

    reminders = await db.user_reminders(1)
    assert len(reminders) == 1
    assert reminders[0].text == "Проверить деплой"
    assert reminders[0].chat_id == 1
    card = session.sent_texts[-1]
    assert "Записал" in card
    assert "18:30" in card
    assert session.calls("sendMessage")[-1].reply_markup is not None


async def test_asks_for_time_when_phrase_has_none(dispatcher, bot, db, session) -> None:
    await dispatcher.feed_update(bot, message_update("купить хлеб"))
    assert session.sent_texts == [texts.NEEDS_TIME]
    assert await db.user_reminder_count(1) == 0


async def test_group_chat_is_ignored_without_mention(dispatcher, bot, db, session) -> None:
    await dispatcher.feed_update(bot, message_update("проверить логи в 18:30", chat_type="group"))
    assert session.sent_texts == []
    assert await db.user_reminder_count(1) == 0


async def test_group_mention_creates_reminder(dispatcher, bot, db, session) -> None:
    await dispatcher.feed_update(
        bot,
        message_update("@test_bot проверить логи в 18:30", chat_type="group", chat_id=-100),
    )
    reminders = await db.user_reminders(1)
    assert len(reminders) == 1
    assert reminders[0].chat_id == -100
    assert reminders[0].text == "Проверить логи"
    assert "Записал" in session.sent_texts[-1]


async def test_group_mention_only_gets_hint(dispatcher, bot, db, session) -> None:
    await dispatcher.feed_update(bot, message_update("@test_bot", chat_type="group"))
    assert session.sent_texts == [texts.GROUP_NOTICE]
    assert await db.user_reminder_count(1) == 0


async def test_list_shows_created_reminders(dispatcher, bot, db, session) -> None:
    await dispatcher.feed_update(bot, message_update("проверить деплой завтра в 18:30"))
    await dispatcher.feed_update(bot, message_update("/list"))

    listing = session.sent_texts[-1]
    assert "Напоминания" in listing
    assert "18:30 — Проверить деплой" in listing


async def test_list_is_empty_by_default(dispatcher, bot, session) -> None:
    await dispatcher.feed_update(bot, message_update("/list"))
    assert session.sent_texts == [texts.EMPTY_LIST]


async def test_snooze_callback_moves_reminder(dispatcher, bot, db, session) -> None:
    await dispatcher.feed_update(bot, message_update("проверить логи через 10 минут"))
    reminder = (await db.user_reminders(1))[0]

    await dispatcher.feed_update(bot, callback_update(f"snooze:{reminder.id}:60"))
    moved = await db.get_reminder(reminder.id)
    assert moved is not None
    assert moved.next_run_at >= reminder.next_run_at + 2900
    assert "Отложено" in session.edited_texts[-1]


async def test_delete_callback(dispatcher, bot, db, session) -> None:
    await dispatcher.feed_update(bot, message_update("проверить логи завтра в 10:00"))
    reminder = (await db.user_reminders(1))[0]

    await dispatcher.feed_update(bot, callback_update(f"del:{reminder.id}"))
    assert await db.user_reminder_count(1) == 0


async def test_done_callback_completes(dispatcher, bot, db, session) -> None:
    await dispatcher.feed_update(bot, message_update("проверить логи завтра в 10:00"))
    reminder = (await db.user_reminders(1))[0]

    await dispatcher.feed_update(bot, callback_update(f"done:{reminder.id}"))
    completed = await db.get_reminder(reminder.id)
    assert completed is not None
    assert completed.status == "done"


async def test_foreign_callback_is_rejected(dispatcher, bot, db, session) -> None:
    await dispatcher.feed_update(bot, message_update("проверить логи завтра в 10:00", user_id=1))
    reminder = (await db.user_reminders(1))[0]

    await dispatcher.feed_update(bot, callback_update(f"del:{reminder.id}", user_id=2))
    assert await db.user_reminder_count(1) == 1
    assert session.calls("answerCallbackQuery")[-1].text == texts.NOT_YOURS


async def test_timezone_command_and_callback(dispatcher, bot, db, session) -> None:
    await dispatcher.feed_update(bot, message_update("/timezone"))
    assert "Europe/Moscow" in session.sent_texts[-1]

    await dispatcher.feed_update(bot, message_update("/timezone Asia/Almaty"))
    assert await db.get_timezone(1) == "Asia/Almaty"

    await dispatcher.feed_update(bot, callback_update("tz:Europe/Moscow"))
    assert await db.get_timezone(1) == "Europe/Moscow"


async def test_unknown_command(dispatcher, bot, session) -> None:
    await dispatcher.feed_update(bot, message_update("/nonsense"))
    assert "Не знаю такую команду" in session.sent_texts[-1]


async def test_allowlist_blocks_strangers(settings, db, session, bot) -> None:
    from dataclasses import replace

    from app.main import create_dispatcher

    restricted = replace(settings, allowed_user_ids=frozenset({7}))
    dispatcher = create_dispatcher(restricted, db)

    await dispatcher.feed_update(bot, message_update("проверить логи в 18:30", user_id=2))
    assert session.sent_texts == [texts.ACCESS_DENIED]
    assert await db.user_reminder_count(2) == 0


async def test_database_is_per_user(dispatcher, bot, db, session) -> None:
    await dispatcher.feed_update(bot, message_update("проверить логи в 18:30", user_id=1))
    await dispatcher.feed_update(bot, message_update("/list", user_id=2))

    assert await db.user_reminder_count(1) == 1
    assert session.sent_texts[-1] == texts.EMPTY_LIST
