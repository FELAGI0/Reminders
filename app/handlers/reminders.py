from __future__ import annotations

import logging
import re
import time
from datetime import datetime

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from app import keyboards, texts
from app.config import Settings
from app.db import Database, Reminder
from app.parser import parse
from app.timeutil import fmt_when, get_zone, now_in, to_epoch

log = logging.getLogger(__name__)


async def _user_now(db: Database, settings: Settings, user_id: int) -> datetime:
    zone_name = await db.get_timezone(user_id) or settings.default_timezone
    return now_in(get_zone(zone_name, settings.default_timezone))


async def _send_list(message: Message, db: Database, settings: Settings, user_id: int) -> None:
    reminders = await db.user_reminders(user_id, limit=10)
    total = await db.user_reminder_count(user_id)
    now = await _user_now(db, settings, user_id)
    markup = keyboards.list_actions(reminders, now) if reminders else None
    await message.answer(texts.render_list(reminders, now, total), reply_markup=markup)


async def cmd_list(message: Message, db: Database, settings: Settings) -> None:
    user_id = message.from_user.id if message.from_user else message.chat.id
    await _send_list(message, db, settings, user_id)


async def on_text(message: Message, bot: Bot, db: Database, settings: Settings) -> None:
    if message.from_user is None or not message.text:
        return

    text = message.text
    if message.chat.type != "private":
        # In groups answer only when addressed, otherwise the bot talks over
        # everyone's conversation.
        username = (await bot.me()).username or ""
        if not username or f"@{username.lower()}" not in text.lower():
            return
        text = re.sub(rf"@{re.escape(username)}", " ", text, flags=re.IGNORECASE).strip()
        if not text:
            await message.answer(texts.GROUP_NOTICE)
            return
    if text.startswith("/"):
        return

    user_id = message.from_user.id
    now = await _user_now(db, settings, user_id)
    parsed = parse(text, now)
    if parsed is None:
        await message.answer(texts.NEEDS_TIME)
        return

    await db.ensure_user(user_id, settings.default_timezone)
    reminder_id = await db.add_reminder(
        user_id=user_id,
        chat_id=message.chat.id,
        text=parsed.text,
        next_run_at=to_epoch(parsed.when),
        repeat=parsed.repeat,
    )
    reminder = await db.get_reminder(reminder_id)
    if reminder is None:
        await message.answer("Не смог сохранить напоминание, попробуй ещё раз.")
        return
    await message.answer(
        texts.render_created(reminder, now),
        reply_markup=keyboards.created(reminder_id),
    )


async def _edit(
    callback: CallbackQuery, text: str, markup: InlineKeyboardMarkup | None = None
) -> None:
    if not isinstance(callback.message, Message):
        return
    try:
        await callback.message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest as exc:
        log.debug("message %s not editable: %s", callback.message.message_id, exc)


async def _resolve(callback: CallbackQuery, db: Database) -> tuple[int, Reminder] | None:
    if callback.data is None or callback.from_user is None:
        await callback.answer(texts.NOT_FOUND)
        return None
    parts = callback.data.split(":")
    if len(parts) < 2 or not parts[1].isdigit():
        await callback.answer(texts.NOT_FOUND)
        return None
    reminder = await db.get_reminder(int(parts[1]))
    if reminder is None or reminder.status != "active":
        await callback.answer(texts.NOT_FOUND)
        return None
    if reminder.user_id != callback.from_user.id:
        await callback.answer(texts.NOT_YOURS, show_alert=True)
        return None
    return reminder.id, reminder


async def cb_snooze(callback: CallbackQuery, db: Database, settings: Settings) -> None:
    resolved = await _resolve(callback, db)
    if resolved is None:
        return
    reminder_id, reminder = resolved
    parts = (callback.data or "").split(":")
    minutes = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 10
    minutes = minutes if minutes > 0 else 10

    await db.reschedule(reminder_id, int(time.time()) + minutes * 60)
    label = "через час" if minutes >= 60 else f"через {minutes} мин"
    await callback.answer(texts.SNOOZED.format(when=label))
    await _edit(callback, f"⏰ <b>{texts.escape(reminder.text)}</b>\n\nОтложено: {label}")


async def cb_done(callback: CallbackQuery, db: Database, settings: Settings) -> None:
    resolved = await _resolve(callback, db)
    if resolved is None:
        return
    reminder_id, reminder = resolved
    if callback.from_user is None:
        return
    now = await _user_now(db, settings, callback.from_user.id)

    recurrence = reminder.recurrence
    if recurrence is not None:
        following = recurrence.next_after(now)
        await db.reschedule(reminder_id, to_epoch(following))
        await callback.answer("Пропущено, напомню в следующий раз")
        await _edit(
            callback,
            f"✅ <b>{texts.escape(reminder.text)}</b>\n\nСледующее — {fmt_when(following, now)}",
        )
        return

    await db.complete(reminder_id)
    await callback.answer("Готово")
    await _edit(callback, f"✅ <b>{texts.escape(reminder.text)}</b>\n\nВыполнено.")


async def cb_delete(callback: CallbackQuery, db: Database) -> None:
    resolved = await _resolve(callback, db)
    if resolved is None:
        return
    reminder_id, reminder = resolved
    await db.soft_delete(reminder_id, reminder.user_id)
    await callback.answer("Удалено")
    await _edit(callback, f"🗑 <b>{texts.escape(reminder.text)}</b>\n\nУдалено.")


async def cb_delete_from_list(callback: CallbackQuery, db: Database, settings: Settings) -> None:
    resolved = await _resolve(callback, db)
    if resolved is None or callback.from_user is None:
        return
    reminder_id, reminder = resolved
    await db.soft_delete(reminder_id, reminder.user_id)
    await callback.answer("Удалено")

    user_id = callback.from_user.id
    reminders = await db.user_reminders(user_id, limit=10)
    total = await db.user_reminder_count(user_id)
    now = await _user_now(db, settings, user_id)
    markup = keyboards.list_actions(reminders, now) if reminders else None
    await _edit(callback, texts.render_list(reminders, now, total), markup)


def create_router() -> Router:
    router = Router(name="reminders")
    router.message.register(cmd_list, Command("list", "ls"))
    router.message.register(on_text, F.text & ~F.text.startswith("/"))
    router.callback_query.register(cb_snooze, F.data.startswith("snooze:"))
    router.callback_query.register(cb_done, F.data.startswith("done:"))
    router.callback_query.register(cb_delete_from_list, F.data.startswith("dl:"))
    router.callback_query.register(cb_delete, F.data.startswith("del:"))
    return router
