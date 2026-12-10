from __future__ import annotations

import asyncio
import contextlib
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import BotCommand

from app import handlers
from app.config import Settings, load_settings
from app.db import Database
from app.scheduler import Scheduler

log = logging.getLogger("app")

COMMANDS = [
    BotCommand(command="list", description="Активные напоминания"),
    BotCommand(command="timezone", description="Часовой пояс"),
    BotCommand(command="help", description="Форматы времени"),
]


def setup_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        format="%(asctime)s %(levelname)-5s %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        stream=sys.stdout,
    )
    logging.getLogger("aiogram.event").setLevel(logging.WARNING)


def create_dispatcher(settings: Settings, db: Database) -> Dispatcher:
    dispatcher = Dispatcher()
    dispatcher["db"] = db
    dispatcher["settings"] = settings
    handlers.access.install(dispatcher)
    dispatcher.include_router(handlers.build_router())
    return dispatcher


async def run(settings: Settings) -> None:
    db = Database(settings.database_path)
    await db.connect()
    log.info("database ready at %s", settings.database_path)

    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(
            parse_mode=ParseMode.HTML,
            link_preview_is_disabled=True,
        ),
    )
    dispatcher = create_dispatcher(settings, db)

    scheduler = Scheduler(bot, db, settings)
    await scheduler.start()

    try:
        me = await bot.get_me()
        log.info("running as @%s", me.username)
        await bot.set_my_commands(COMMANDS)
        await dispatcher.start_polling(
            bot,
            allowed_updates=["message", "callback_query"],
            handle_signals=True,
        )
    finally:
        await scheduler.stop()
        with contextlib.suppress(Exception):
            await bot.session.close()
        await db.close()
        log.info("stopped")


def main() -> None:
    settings = load_settings()
    setup_logging(settings.log_level)
    with contextlib.suppress(KeyboardInterrupt, SystemExit):
        asyncio.run(run(settings))


if __name__ == "__main__":
    main()
