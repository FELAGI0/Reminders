from __future__ import annotations

import logging
from zoneinfo import ZoneInfo

from aiogram import F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import CallbackQuery, Message

from app import keyboards, texts
from app.config import Settings
from app.db import Database

log = logging.getLogger(__name__)


async def cmd_start(message: Message, db: Database, settings: Settings) -> None:
    if message.from_user is not None:
        await db.ensure_user(message.from_user.id, settings.default_timezone)
    await message.answer(texts.START)


async def cmd_help(message: Message) -> None:
    await message.answer(texts.HELP)


async def cmd_id(message: Message) -> None:
    user_id = message.from_user.id if message.from_user else 0
    chat_id = message.chat.id
    await message.answer(f"Твой ID: <code>{user_id}</code>\nЭтот чат: <code>{chat_id}</code>")


async def cmd_timezone(
    message: Message,
    command: CommandObject,
    db: Database,
    settings: Settings,
) -> None:
    user_id = message.from_user.id if message.from_user else message.chat.id
    argument = (command.args or "").strip()

    if argument:
        try:
            ZoneInfo(argument)
        except Exception:
            await message.answer(texts.TZ_UNKNOWN)
            return
        await db.set_timezone(user_id, argument)
        await message.answer(texts.TZ_CHANGED.format(zone=argument))
        return

    current = await db.get_timezone(user_id) or settings.default_timezone
    await message.answer(
        texts.TZ_PROMPT.format(zone=current),
        reply_markup=keyboards.timezones(current),
    )


async def cb_timezone(callback: CallbackQuery, db: Database, settings: Settings) -> None:
    if callback.from_user is None or callback.data is None:
        await callback.answer()
        return
    zone = callback.data.split(":", 1)[1]
    try:
        ZoneInfo(zone)
    except Exception:
        await callback.answer(texts.TZ_UNKNOWN, show_alert=True)
        return

    await db.set_timezone(callback.from_user.id, zone)
    await callback.answer(texts.TZ_CHANGED.format(zone=zone)[:190])
    if isinstance(callback.message, Message):
        try:
            await callback.message.edit_text(
                texts.TZ_PROMPT.format(zone=zone),
                reply_markup=keyboards.timezones(zone),
            )
        except Exception:
            log.debug("timezone message is not editable anymore")


async def unknown_command(message: Message) -> None:
    await message.answer(texts.UNKNOWN_COMMAND)


def create_router() -> Router:
    router = Router(name="common")
    router.message.register(cmd_start, CommandStart())
    router.message.register(cmd_help, Command("help"))
    router.message.register(cmd_id, Command("id"))
    router.message.register(cmd_timezone, Command("timezone", "tz"))
    router.callback_query.register(cb_timezone, F.data.startswith("tz:"))
    return router
