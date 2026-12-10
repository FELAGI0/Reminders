from __future__ import annotations

from aiogram import BaseMiddleware, Router
from aiogram.types import CallbackQuery, Message, TelegramObject

from app import texts
from app.config import Settings


class AccessMiddleware(BaseMiddleware):
    """Optional allowlist: empty ALLOWED_USER_IDS means the bot is open."""

    async def __call__(
        self,
        handler,
        event: TelegramObject,
        data: dict,
    ):
        settings: Settings = data["settings"]
        user = data.get("event_from_user")
        if settings.access_restricted and (
            user is None or user.id not in settings.allowed_user_ids
        ):
            if isinstance(event, Message):
                await event.answer(texts.ACCESS_DENIED)
            elif isinstance(event, CallbackQuery):
                await event.answer(texts.ACCESS_DENIED, show_alert=True)
            return None
        return await handler(event, data)


def install(dispatcher) -> None:
    middleware = AccessMiddleware()
    dispatcher.message.outer_middleware(middleware)
    dispatcher.callback_query.outer_middleware(middleware)
    return None


__all__ = ["AccessMiddleware", "Router", "install"]
