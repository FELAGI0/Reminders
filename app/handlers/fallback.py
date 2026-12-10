from __future__ import annotations

from aiogram import F, Router
from aiogram.types import Message

from app import texts


async def unknown_command(message: Message) -> None:
    await message.answer(texts.UNKNOWN_COMMAND)


def create_router() -> Router:
    router = Router(name="fallback")
    router.message.register(unknown_command, F.text.startswith("/"))
    return router
