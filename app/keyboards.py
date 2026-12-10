from __future__ import annotations

from datetime import datetime

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.db import Reminder
from app.timeutil import fmt_clock

TIMEZONE_CHOICES = (
    ("Москва", "Europe/Moscow"),
    ("Киев", "Europe/Kyiv"),
    ("Минск", "Europe/Minsk"),
    ("Алматы", "Asia/Almaty"),
    ("Тбилиси", "Asia/Tbilisi"),
    ("Ереван", "Asia/Yerevan"),
    ("Дубай", "Asia/Dubai"),
    ("UTC", "UTC"),
)


def created(reminder_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="+10 минут", callback_data=f"snooze:{reminder_id}:10"),
        InlineKeyboardButton(text="+1 час", callback_data=f"snooze:{reminder_id}:60"),
    )
    builder.row(
        InlineKeyboardButton(text="Готово", callback_data=f"done:{reminder_id}"),
        InlineKeyboardButton(text="Удалить", callback_data=f"del:{reminder_id}"),
    )
    return builder.as_markup()


def alert(reminder: Reminder) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="+10 минут", callback_data=f"snooze:{reminder.id}:10"),
        InlineKeyboardButton(text="+1 час", callback_data=f"snooze:{reminder.id}:60"),
    )
    done_text = "Пропустить" if reminder.repeat_kind else "Готово"
    builder.row(
        InlineKeyboardButton(text=done_text, callback_data=f"done:{reminder.id}"),
        InlineKeyboardButton(text="Удалить", callback_data=f"del:{reminder.id}"),
    )
    return builder.as_markup()


def list_actions(reminders: list[Reminder], now: datetime) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for reminder in reminders:
        when = datetime.fromtimestamp(reminder.next_run_at, now.tzinfo)
        text = reminder.text if len(reminder.text) <= 40 else reminder.text[:39] + "…"
        builder.row(
            InlineKeyboardButton(
                text=f"Удалить · {fmt_clock(when)} · {text}"[:62],
                callback_data=f"dl:{reminder.id}",
            )
        )
    return builder.as_markup()


def timezones(current: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for label, zone in TIMEZONE_CHOICES:
        mark = "· " if zone == current else ""
        builder.button(text=f"{mark}{label}", callback_data=f"tz:{zone}")
    builder.adjust(2)
    return builder.as_markup()
