from __future__ import annotations

from datetime import datetime

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.db import Reminder
from app.parser import repeat_days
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

_DAY_LABELS = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")


def _button(text: str, callback_data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=callback_data)


def created(reminder_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        _button("+10 минут", f"snooze:{reminder_id}:10"),
        _button("+1 час", f"snooze:{reminder_id}:60"),
    )
    builder.row(
        _button("Повтор", f"rep:{reminder_id}"),
        _button("Готово", f"done:{reminder_id}"),
        _button("Удалить", f"del:{reminder_id}"),
    )
    return builder.as_markup()


def alert(reminder: Reminder) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        _button("+10 минут", f"snooze:{reminder.id}:10"),
        _button("+1 час", f"snooze:{reminder.id}:60"),
    )
    done_text = "Пропустить" if reminder.repeat_kind else "Готово"
    builder.row(
        _button(done_text, f"done:{reminder.id}"),
        _button("Удалить", f"del:{reminder.id}"),
    )
    return builder.as_markup()


def list_actions(reminders: list[Reminder], now: datetime) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for reminder in reminders:
        when = datetime.fromtimestamp(reminder.next_run_at, now.tzinfo)
        text = reminder.text if len(reminder.text) <= 34 else reminder.text[:33] + "…"
        builder.row(
            _button(f"🔁 {fmt_clock(when)} · {text}"[:62], f"rep:{reminder.id}"),
            _button("🗑", f"dl:{reminder.id}"),
        )
    return builder.as_markup()


def repeat_menu(reminder: Reminder) -> InlineKeyboardMarkup:
    selected = set(repeat_days(reminder.recurrence))
    builder = InlineKeyboardBuilder()

    def day_button(index: int) -> InlineKeyboardButton:
        label = f"{_DAY_LABELS[index]} ✓" if index in selected else _DAY_LABELS[index]
        return _button(label, f"repd:{reminder.id}:{index}")

    builder.row(*(day_button(index) for index in range(4)))
    builder.row(*(day_button(index) for index in range(4, 7)))
    builder.row(
        _button("Будни", f"repw:{reminder.id}"),
        _button("Выходные", f"repe:{reminder.id}"),
    )
    builder.row(
        _button("Каждый день", f"repa:{reminder.id}"),
        _button("Не повторять", f"repn:{reminder.id}"),
    )
    builder.row(_button("Готово", f"repq:{reminder.id}"))
    return builder.as_markup()


def timezones(current: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for label, zone in TIMEZONE_CHOICES:
        mark = "· " if zone == current else ""
        builder.button(text=f"{mark}{label}", callback_data=f"tz:{zone}")
    builder.adjust(2)
    return builder.as_markup()
