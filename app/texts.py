from __future__ import annotations

import html
from datetime import datetime

from app.db import Reminder
from app.timeutil import describe_offset, fmt_clock, fmt_date, fmt_when, humanize_past

START = (
    "Привет. Я напоминаю о делах — просто напиши, что и когда.\n\n"
    "<b>Например:</b>\n"
    "• проверить деплой завтра в 18:30\n"
    "• позвонить маме в 9 вечера\n"
    "• стендап по будням в 10:00\n"
    "• выпить воды через 30 минут\n\n"
    "/list — что уже стоит\n"
    "/timezone — часовой пояс\n"
    "/help — все форматы времени"
)

HELP = (
    "<b>Как поставить напоминание</b>\n"
    "Одним сообщением: сначала дело, потом время.\n\n"
    "<b>Время</b>\n"
    "18:30 · в 18:30 · в 6 вечера · в 9 утра\n"
    "в полдень · в полночь\n\n"
    "<b>День</b>\n"
    "сегодня · завтра · послезавтра\n"
    "в пятницу · в понедельник (ближайший)\n"
    "12 декабря · 12.12 · 12.12.2027\n\n"
    "<b>Через сколько</b>\n"
    "через 10 минут · через 2 часа · через полчаса · через 3 дня\n\n"
    "<b>Повторы</b>\n"
    "каждый день в 8:00 · по будням в 10:00\n"
    "каждую пятницу в 19:00 · по выходным в 11:00\n"
    "Или кнопка «Повтор» под напоминанием: там отмечаешь дни недели вручную.\n\n"
    "Без времени ставлю 09:00, без дня — ближайший подходящий момент."
)

NEEDS_TIME = (
    "Не понял, когда напомнить. Попробуй так:\n"
    "• позвонить маме завтра в 18:00\n"
    "• проверить логи через 2 часа\n"
    "• стендап по будням в 10:00"
)

GROUP_NOTICE = "Я работаю в личных сообщениях — напиши мне туда, и я всё запомню."

ACCESS_DENIED = "Этот бот приватный — доступа нет."

TZ_PROMPT = "Часовой пояс: <b>{zone}</b>\nВыбери другой, если нужно:"
TZ_CHANGED = "Готово, теперь я считаю время по <b>{zone}</b>."
TZ_UNKNOWN = "Не знаю такой часовой пояс. Пример: /timezone Europe/Moscow"

EMPTY_LIST = (
    "Пока ничего не запланировано.\n\n"
    "Напиши, например:\n"
    "• проверить деплой завтра в 18:30\n"
    "• выпить воды через 30 минут"
)

LIST_TITLE = "<b>Напоминания</b> · {count}"

DELETED = "Удалил: <i>{text}</i>"
DONE = "Отметил выполненным: <i>{text}</i>"
SNOOZED = "Ок, напомню {when}."
NOT_FOUND = "Это напоминание уже неактивно."
NOT_YOURS = "Это не твоё напоминание."
UNKNOWN_COMMAND = "Не знаю такую команду. Список — /help"


def escape(text: str) -> str:
    return html.escape(text, quote=False)


def _capitalize(text: str) -> str:
    return text[0].upper() + text[1:] if text else text


def repeat_label(reminder: Reminder) -> str | None:
    recurrence = reminder.recurrence
    if recurrence is None:
        return None
    return f"{recurrence.describe()} в {recurrence.hour:02d}:{recurrence.minute:02d}"


def render_created(reminder: Reminder, now: datetime, title: str = "Записал") -> str:
    when = datetime.fromtimestamp(reminder.next_run_at, now.tzinfo)
    lines = [
        f"<b>{title}</b>",
        "",
        f"📌 {escape(reminder.text)}",
        f"🕒 {_capitalize(fmt_when(when, now))} · {describe_offset(when, now)}",
    ]
    repeat = repeat_label(reminder)
    if repeat:
        lines.append(f"🔁 {repeat}")
    return "\n".join(lines)


def render_repeat_menu(reminder: Reminder, now: datetime) -> str:
    when = datetime.fromtimestamp(reminder.next_run_at, now.tzinfo)
    repeat = repeat_label(reminder)
    lines = [
        "<b>Повтор</b>",
        "",
        f"📌 {escape(reminder.text)}",
        f"🕒 {_capitalize(fmt_when(when, now))}",
        "",
    ]
    if repeat:
        lines.append(f"Сейчас: {repeat}")
        lines.append(f"Отметь дни — напоминание будет приходить в {fmt_clock(when)}.")
    else:
        lines.append("Сейчас: без повтора.")
        lines.append(f"Отметь дни, чтобы повторять в {fmt_clock(when)}.")
    return "\n".join(lines)


def render_alert(reminder: Reminder, now: datetime, *, missed_seconds: float = 0) -> str:
    when = datetime.fromtimestamp(reminder.next_run_at, now.tzinfo)
    lines = [f"🔔 <b>{escape(reminder.text)}</b>", ""]
    if missed_seconds > 180:
        lines.append(
            f"⚠️ Планировалось на {fmt_clock(when)} ({humanize_past(missed_seconds)}), "
            "но я был офлайн."
        )
    else:
        lines.append(f"🕒 {_capitalize(fmt_when(when, now))}")
    repeat = repeat_label(reminder)
    if repeat:
        lines.append(f"🔁 {repeat}")
    return "\n".join(lines)


def render_list(reminders: list[Reminder], now: datetime, total: int) -> str:
    if not reminders:
        return EMPTY_LIST

    lines = [LIST_TITLE.format(count=total), ""]
    current_day = None
    for reminder in reminders:
        when = datetime.fromtimestamp(reminder.next_run_at, now.tzinfo)
        if when.date() != current_day:
            current_day = when.date()
            if lines[-1] != "":
                lines.append("")
            lines.append(f"<b>{_capitalize(fmt_date(when, now))}</b>")
        marker = " 🔁" if reminder.repeat_kind else ""
        lines.append(f"• {fmt_clock(when)} — {escape(reminder.text)}{marker}")
    if total > len(reminders):
        lines.append(f"\n…и ещё {total - len(reminders)}")
    return "\n".join(lines).strip()
