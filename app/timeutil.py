from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

_MONTHS_GENITIVE = (
    "января",
    "февраля",
    "марта",
    "апреля",
    "мая",
    "июня",
    "июля",
    "августа",
    "сентября",
    "октября",
    "ноября",
    "декабря",
)

_DAY_WORDS = {-1: "вчера", 0: "сегодня", 1: "завтра", 2: "послезавтра"}


def get_zone(name: str, fallback: str = "Europe/Moscow") -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except Exception:
        return ZoneInfo(fallback)


def now_in(tz: ZoneInfo) -> datetime:
    return datetime.now(tz).replace(microsecond=0)


def from_epoch(timestamp: int, tz: ZoneInfo) -> datetime:
    return datetime.fromtimestamp(timestamp, tz).replace(microsecond=0)


def to_epoch(moment: datetime) -> int:
    return int(moment.timestamp())


def plural(number: int, one: str, few: str, many: str) -> str:
    number = abs(number)
    if number % 10 == 1 and number % 100 != 11:
        return one
    if 2 <= number % 10 <= 4 and not 12 <= number % 100 <= 14:
        return few
    return many


def fmt_clock(moment: datetime) -> str:
    return moment.strftime("%H:%M")


def fmt_date(moment: datetime, now: datetime) -> str:
    day_delta = (moment.date() - now.date()).days
    if day_delta in _DAY_WORDS:
        return _DAY_WORDS[day_delta]
    text = f"{moment.day} {_MONTHS_GENITIVE[moment.month - 1]}"
    if moment.year != now.year:
        text += f" {moment.year}"
    return text


def fmt_when(moment: datetime, now: datetime) -> str:
    """'сегодня в 18:30' style label in the user's timezone."""
    if moment.date() == now.date() and moment <= now:
        return f"сегодня в {fmt_clock(moment)}"
    return f"{fmt_date(moment, now)} в {fmt_clock(moment)}"


def humanize_delta(seconds: float) -> str:
    if seconds <= 1:
        return "сейчас"
    seconds = int(seconds)
    if seconds < 60:
        return f"через {seconds} сек"
    if seconds < 3600:
        minutes = seconds // 60
        return f"через {minutes} мин"
    if seconds < 86400:
        hours, remainder = divmod(seconds, 3600)
        minutes = remainder // 60
        if minutes:
            return f"через {hours} ч {minutes} мин"
        return f"через {hours} ч"
    days = seconds // 86400
    return f"через {days} {plural(days, 'день', 'дня', 'дней')}"


def humanize_past(seconds: float) -> str:
    """'2 ч назад' for the overdue label."""
    seconds = abs(int(seconds))
    if seconds < 60:
        return f"{seconds} сек назад"
    if seconds < 3600:
        return f"{seconds // 60} мин назад"
    if seconds < 86400:
        hours = seconds // 3600
        return f"{hours} {plural(hours, 'час', 'часа', 'часов')} назад"
    days = seconds // 86400
    return f"{days} {plural(days, 'день', 'дня', 'дней')} назад"


def describe_offset(moment: datetime, now: datetime) -> str:
    delta = (moment - now).total_seconds()
    if delta < -60:
        return humanize_past(delta)
    return humanize_delta(delta)


__all__ = [
    "describe_offset",
    "fmt_clock",
    "fmt_date",
    "fmt_when",
    "from_epoch",
    "get_zone",
    "humanize_delta",
    "humanize_past",
    "now_in",
    "plural",
    "timedelta",
    "to_epoch",
]
