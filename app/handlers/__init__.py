from __future__ import annotations

from aiogram import Router

from app.handlers import access, common, fallback, reminders


def build_router() -> Router:
    root = Router(name="root")
    root.include_router(common.create_router())
    root.include_router(reminders.create_router())
    # The catch-all router goes last, otherwise it swallows every command.
    root.include_router(fallback.create_router())
    return root


__all__ = ["access", "build_router", "common", "fallback", "reminders"]
