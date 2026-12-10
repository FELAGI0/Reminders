"""Russian reminder phrase parser.

`parse("проверить деплой завтра в 18:30", now)` -> reminder text + absolute time
+ optional recurrence. Everything is regex based on purpose: predictable, fast,
no external NLP dependency, easy to extend with one more phrase.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import datetime, time, timedelta
from typing import Literal

RepeatKind = Literal["daily", "weekly"]

DEFAULT_HOUR = 9
MAX_TEXT_LENGTH = 400

_WEEKDAY_ACCUSATIVE = (
    "понедельник",
    "вторник",
    "среду",
    "четверг",
    "пятницу",
    "субботу",
    "воскресенье",
)
_WEEKDAY_FEMININE = frozenset({2, 4, 5})
_WEEKDAY_SHORT = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")
_WEEKDAYS = (0, 1, 2, 3, 4)

_MONTH_PREFIXES = {
    "янв": 1,
    "фев": 2,
    "мар": 3,
    "апр": 4,
    "май": 5,
    "мая": 5,
    "мае": 5,
    "июн": 6,
    "июл": 7,
    "авг": 8,
    "сен": 9,
    "окт": 10,
    "ноя": 11,
    "дек": 12,
}

# --- surfaces ---------------------------------------------------------------

_SPACES_RE = re.compile(r"\s+")
_TRANSLATION = str.maketrans({"–": "-", "—": "-", "−": "-", "\u00a0": " ", "\u2009": " "})

_WEEKDAY_BODY = (
    r"понедельник(?:а|у|ом|е|ам|ами|ах)?"
    r"|вторник(?:а|у|ом|е|ам|ами|ах)?"
    r"|сред(?:а|у|ы|е|ам|ами|ах)"
    r"|четверг(?:а|у|ом|е|ам|ами|ах)?"
    r"|пятниц(?:а|у|ы|е|ам|ами|ах)"
    r"|суббот(?:а|у|ы|е|ам|ами|ах)"
    r"|воскресень(?:е|я|ю|ем|ям|ями|ях)?"
)
_WEEKDAY_RE = re.compile(
    rf"(?<![а-яa-z])(?P<wd>{_WEEKDAY_BODY})(?![а-яa-z])",
)
_WEEKDAY_SHORT_RE = re.compile(r"(?<![а-яa-z])(?P<wd>пн|вт|ср|чт|чтв|пт|сб|вс)(?![а-яa-z])")

_WEEKDAY_STEMS = (
    ("воскресен", 6),
    ("понедельник", 0),
    ("вторник", 1),
    ("четверг", 3),
    ("пятниц", 4),
    ("суббот", 5),
    ("сред", 2),
)

_DAY_WORD_RE = re.compile(
    r"(?<![а-яa-z])(?P<w>послезавтра|после\s+завтра|завтра|сегодня)(?![а-яa-z])"
)

_MONTH_NAME_BODY = (
    r"январ(?:ь|я|е)?|феврал(?:ь|я|е)?|март(?:а|е)?|апрел(?:ь|я|е)?"
    r"|ма(?:й|я|е)|июн(?:ь|я|е)?|июл(?:ь|я|е)?|август(?:а|е)?"
    r"|сентябр(?:ь|я|е)?|октябр(?:ь|я|е)?|ноябр(?:ь|я|е)?|декабр(?:ь|я|е)?"
)
_MONTH_NAME_RE = re.compile(
    rf"(?<!\d)(?P<d>[1-9]|[12]\d|3[01])\s+(?P<mon>{_MONTH_NAME_BODY})(?:\s+(?P<y>\d{{4}}))?",
)
_NUMERIC_DATE_RE = re.compile(
    r"(?<!\d)(?P<d>[1-9]|[12]\d|3[01])[./](?P<m>[1-9]|1[0-2])(?:[./](?P<y>\d{2,4}))?(?!\d)",
)

_COLON_TIME_RE = re.compile(
    r"(?<!\d)(?P<h>[01]?\d|2[0-3])\s*[:.]\s*(?P<m>[0-5]\d)"
    r"(?:\s*(?P<mer>утра|утром|дня|днем|вечера|вечером|ночи|ночью))?"
    r"(?!\d)",
)
_AT_TIME_RE = re.compile(
    r"(?<![а-яa-z])(?:в|во|к|ко)\s+(?P<h>[01]?\d|2[0-3])"
    r"(?:\s*(?:час(?:а|ов)?|ч)(?![а-яa-z]))?"
    r"(?:\s*(?P<mer>утра|утром|дня|днем|вечера|вечером|ночи|ночью))?"
    r"(?![а-яa-z\d])",
)
_MERIDIEM_TIME_RE = re.compile(
    r"(?<!\d)(?P<h>[01]?\d|2[0-3])\s*(?P<mer>утра|утром|дня|днем|вечера|вечером|ночи|ночью)"
    r"(?![а-яa-z])",
)
_NOON_RE = re.compile(r"(?<![а-яa-z])(?:в\s+)?(?P<w>полдень|полночь|полудня)(?![а-яa-z])")

_NUMBER_WORDS = {
    "один": 1,
    "одну": 1,
    "одна": 1,
    "два": 2,
    "две": 2,
    "три": 3,
    "четыре": 4,
    "пять": 5,
    "шесть": 6,
    "семь": 7,
    "восемь": 8,
    "девять": 9,
    "десять": 10,
    "одиннадцать": 11,
    "двенадцать": 12,
    "пятнадцать": 15,
    "двадцать": 20,
    "тридцать": 30,
    "сорок": 40,
    "полтора": 1.5,
}
_NUMBER_BODY = r"\d+(?:[.,]\d+)?|" + "|".join(sorted(_NUMBER_WORDS, key=len, reverse=True))
_UNIT_BODY = (
    r"секунд\w*|сек|минут\w*|мин|час(?:а|ов)?|ч|день|дня|дней|дн\w*|сут\w*"
    r"|недел\w*|месяц\w*|год(?:а)?|лет"
)
_RELATIVE_RE = re.compile(
    rf"(?<![а-яa-z])через\s+(?:(?P<n>{_NUMBER_BODY})\s*)?(?P<unit>{_UNIT_BODY})(?![а-яa-z])",
)
_HALF_HOUR_RE = re.compile(r"(?<![а-яa-z])через\s+полчаса(?![а-яa-z])")

_REPEAT_WEEKEND_RE = re.compile(
    r"(?<![а-яa-z])(?:по\s+выходным|в\s+выходные|каждые\s+выходные)(?![а-яa-z])",
)
_REPEAT_BUSINESS_RE = re.compile(
    r"(?<![а-яa-z])(?:по\s+будням|по\s+будним\s+дням|по\s+рабочим\s+дням|в\s+будни"
    r"|каждый\s+будний\s+день)(?![а-яa-z])",
)
_REPEAT_DAILY_RE = re.compile(
    r"(?<![а-яa-z])(?:кажд\w*\s+(?:божий\s+)?день|ежедневно|каждодневно|каждый\s+день"
    r"|каждые\s+сутки|каждое\s+(?:утро|вечер|день)|каждую\s+ночь)(?![а-яa-z])",
)
_REPEAT_WEEKLY_RE = re.compile(
    rf"(?<![а-яa-z])(?:кажд(?:ый|ую|ое)\s+(?P<wd>{_WEEKDAY_BODY})"
    rf"|по\s+(?P<wd2>{_WEEKDAY_BODY}))(?![а-яa-z])",
)

_PREPOSITION_TAIL_RE = re.compile(r"(?<![а-яa-z])(?:в|во|к|ко|на|до)\s+$")

_LEADING_FILLERS_RE = re.compile(
    r"^(?:напомни(?:ть|те)?|напоминай|напоминание|напоминалка|не\s+забудь|не\s+забыть"
    r"|мне|пожалуйста|плиз|срочно|важно)\b[\s,:.;—-]*",
)
_TRAILING_JUNK_RE = re.compile(
    r"(?:^|\s)(?:в|во|к|ко|на|до|с|и|а|же|уже|это)$|[\s,.;:!?—–-]+$",
)


def normalize(raw: str) -> str:
    # No ё→е folding: keywords never contain ё, and the reminder body keeps
    # the user's spelling.
    text = raw.strip().lower().translate(_TRANSLATION)
    return _SPACES_RE.sub(" ", text)


@dataclass(frozen=True, slots=True)
class Recurrence:
    kind: RepeatKind
    days: tuple[int, ...] = ()
    hour: int = DEFAULT_HOUR
    minute: int = 0

    def matches(self, weekday: int) -> bool:
        if self.kind == "daily":
            return True
        return weekday in self.days

    def next_after(self, moment: datetime) -> datetime:
        """First matching slot strictly after `moment` (same timezone)."""
        zone = moment.tzinfo
        for offset in range(0, 8):
            day = (moment + timedelta(days=offset)).date()
            if not self.matches(day.weekday()):
                continue
            candidate = datetime.combine(day, time(self.hour, self.minute), tzinfo=zone)
            if candidate > moment:
                return candidate
        raise ValueError("recurrence has no reachable day")

    def describe(self) -> str:
        days = repeat_days(self)
        if len(days) == 7:
            return "каждый день"
        if days == _WEEKDAYS:
            return "по будням"
        if days == (5, 6):
            return "по выходным"
        if len(days) == 1:
            day = days[0]
            prefix = "каждую" if day in _WEEKDAY_FEMININE else "каждый"
            return f"{prefix} {_WEEKDAY_ACCUSATIVE[day]}"
        return "по " + ", ".join(_WEEKDAY_SHORT[day] for day in days)


ALL_WEEKDAYS = (0, 1, 2, 3, 4, 5, 6)


def repeat_days(recurrence: Recurrence | None) -> tuple[int, ...]:
    """Days a reminder actually repeats on; empty tuple means no repeat."""
    if recurrence is None:
        return ()
    if recurrence.kind == "daily":
        return ALL_WEEKDAYS
    return tuple(sorted(set(recurrence.days)))


def make_recurrence(days: Iterable[int], hour: int, minute: int) -> Recurrence | None:
    unique = tuple(sorted({day for day in days if 0 <= day <= 6}))
    if not unique:
        return None
    if len(unique) == 7:
        return Recurrence(kind="daily", days=(), hour=hour, minute=minute)
    return Recurrence(kind="weekly", days=unique, hour=hour, minute=minute)


@dataclass(frozen=True, slots=True)
class Parsed:
    text: str
    when: datetime
    repeat: Recurrence | None = None
    time_assumed: bool = False

    @property
    def is_repeating(self) -> bool:
        return self.repeat is not None


@dataclass(slots=True)
class _DateSpec:
    kind: Literal["today", "tomorrow", "after_tomorrow", "weekday", "calendar"]
    weekday: int = 0
    day: int = 0
    month: int = 0
    year: int | None = None


def _blank(work: str, match: re.Match[str], *, with_preposition: bool = False) -> str:
    start = match.start()
    if with_preposition:
        prep = _PREPOSITION_TAIL_RE.search(work[:start])
        if prep is not None:
            start = prep.start()
    return work[:start] + " " * (match.end() - start) + work[match.end() :]


def _month_number(word: str) -> int | None:
    for size in (3, 2):
        number = _MONTH_PREFIXES.get(word[:size])
        if number is not None:
            return number
    return None


def _weekday_number(word: str) -> int | None:
    word = word.lower()
    if word in _WEEKDAY_SHORT:
        return _WEEKDAY_SHORT.index(word)
    if word.startswith("чтв"):
        return 3
    for stem, number in _WEEKDAY_STEMS:
        if word.startswith(stem):
            return number
    return None


def _meridiem_hour(hour: int, meridiem: str | None) -> int:
    if not meridiem:
        return hour
    if meridiem.startswith("утр"):
        return 0 if hour == 12 else hour
    if meridiem.startswith("дн"):
        return 12 if hour == 12 else (hour + 12 if 1 <= hour <= 11 else hour)
    if meridiem.startswith("вечер"):
        return 0 if hour == 12 else (hour + 12 if 1 <= hour <= 11 else hour)
    if meridiem.startswith("ноч"):
        if hour == 12:
            return 0
        return hour + 12 if 6 <= hour <= 11 else hour
    return hour


def _number_value(token: str) -> float | None:
    token = token.strip().replace(",", ".")
    if not token:
        return None
    if token in _NUMBER_WORDS:
        return float(_NUMBER_WORDS[token])
    try:
        return float(token)
    except ValueError:
        return None


def _unit_seconds(unit: str) -> int | None:
    unit = unit.lower()
    if unit.startswith(("сек",)):
        return 1
    if unit.startswith(("мин",)):
        return 60
    if unit in {"ч"} or unit.startswith("час"):
        return 3600
    if unit.startswith(("дн", "день", "дня", "дней", "сут")):
        return 86400
    if unit.startswith("недел"):
        return 7 * 86400
    if unit.startswith("месяц"):
        return 30 * 86400
    if unit in {"год", "года", "лет"}:
        return 365 * 86400
    return None


def _detect_repeat(work: str) -> tuple[Recurrence | None, str]:
    for pattern, days in (
        (_REPEAT_WEEKEND_RE, (5, 6)),
        (_REPEAT_BUSINESS_RE, _WEEKDAYS),
        (_REPEAT_DAILY_RE, ()),
    ):
        match = pattern.search(work)
        if match:
            kind: RepeatKind = "daily" if not days else "weekly"
            return Recurrence(kind=kind, days=days), _blank(work, match)

    match = _REPEAT_WEEKLY_RE.search(work)
    if match:
        word = match.group("wd") or match.group("wd2") or ""
        number = _weekday_number(word)
        if number is not None:
            return Recurrence(kind="weekly", days=(number,)), _blank(work, match)
    return None, work


def _detect_date(work: str) -> tuple[_DateSpec | None, str]:
    match = _DAY_WORD_RE.search(work)
    if match:
        word = match.group("w")
        if word.startswith("после"):
            return _DateSpec(kind="after_tomorrow"), _blank(work, match, with_preposition=True)
        if word == "завтра":
            return _DateSpec(kind="tomorrow"), _blank(work, match, with_preposition=True)
        return _DateSpec(kind="today"), _blank(work, match, with_preposition=True)

    match = _WEEKDAY_RE.search(work) or _WEEKDAY_SHORT_RE.search(work)
    if match:
        number = _weekday_number(match.group("wd"))
        if number is not None:
            return (
                _DateSpec(kind="weekday", weekday=number),
                _blank(work, match, with_preposition=True),
            )

    match = _MONTH_NAME_RE.search(work)
    if match:
        month = _month_number(match.group("mon"))
        if month:
            year = int(match.group("y")) if match.group("y") else None
            return (
                _DateSpec(kind="calendar", day=int(match.group("d")), month=month, year=year),
                _blank(work, match, with_preposition=True),
            )

    match = _NUMERIC_DATE_RE.search(work)
    if match:
        # "в 12.12" is a clock reading, not December 12th.
        prefix = work[: match.start()].rstrip()
        if not prefix.endswith(("в", "во", "к", "ко")):
            year = int(match.group("y")) if match.group("y") else None
            if year is not None and year < 100:
                year += 2000
            return (
                _DateSpec(
                    kind="calendar",
                    day=int(match.group("d")),
                    month=int(match.group("m")),
                    year=year,
                ),
                _blank(work, match, with_preposition=True),
            )
    return None, work


def _detect_time(work: str) -> tuple[tuple[int, int], str] | None:
    match = _NOON_RE.search(work)
    if match:
        hour = 12 if match.group("w") != "полночь" else 0
        return (hour, 0), _blank(work, match, with_preposition=True)

    match = _COLON_TIME_RE.search(work)
    if match:
        hour = _meridiem_hour(int(match.group("h")), match.group("mer"))
        return (hour, int(match.group("m"))), _blank(work, match, with_preposition=True)

    match = _AT_TIME_RE.search(work)
    if match:
        hour = _meridiem_hour(int(match.group("h")), match.group("mer"))
        return (hour, 0), _blank(work, match, with_preposition=True)

    match = _MERIDIEM_TIME_RE.search(work)
    if match:
        hour = _meridiem_hour(int(match.group("h")), match.group("mer"))
        return (hour, 0), _blank(work, match, with_preposition=True)
    return None


def _detect_relative(work: str, now: datetime) -> tuple[datetime, str] | None:
    match = _HALF_HOUR_RE.search(work)
    if match:
        return now + timedelta(minutes=30), _blank(work, match)

    match = _RELATIVE_RE.search(work)
    if not match:
        return None
    unit = match.group("unit")
    seconds = _unit_seconds(unit)
    if seconds is None:
        return None
    amount = _number_value(match.group("n") or "1")
    if amount is None:
        return None
    return now + timedelta(seconds=int(amount * seconds)), _blank(work, match)


def _resolve_date(spec: _DateSpec | None, now: datetime) -> datetime.date:
    if spec is None:
        return now.date()
    if spec.kind == "today":
        return now.date()
    if spec.kind == "tomorrow":
        return now.date() + timedelta(days=1)
    if spec.kind == "after_tomorrow":
        return now.date() + timedelta(days=2)
    if spec.kind == "weekday":
        delta = (spec.weekday - now.weekday()) % 7
        return now.date() + timedelta(days=delta)
    year = spec.year or now.year
    try:
        return datetime(year, spec.month, spec.day).date()
    except ValueError:
        return now.date()


def _combine(spec: _DateSpec | None, now: datetime, hour: int, minute: int) -> datetime:
    zone = now.tzinfo
    day = _resolve_date(spec, now)
    candidate = datetime.combine(day, time(hour, minute), tzinfo=zone)

    if spec is None:
        if candidate <= now + timedelta(seconds=30):
            candidate += timedelta(days=1)
        return candidate

    if spec.kind == "weekday":
        if candidate <= now + timedelta(seconds=30):
            candidate += timedelta(days=7)
        return candidate

    if spec.kind == "calendar" and spec.year is None and candidate <= now:
        try:
            candidate = candidate.replace(year=candidate.year + 1)
        except ValueError:
            candidate += timedelta(days=365)
        return candidate

    if spec.kind == "today" and candidate <= now + timedelta(seconds=30):
        return candidate + timedelta(days=1)
    return candidate


def clean_text(work: str) -> str:
    text = _SPACES_RE.sub(" ", work).strip()
    text = text.strip(" \t,.;:!?—–-")
    previous = None
    while previous != text:
        previous = text
        text = _LEADING_FILLERS_RE.sub("", text).strip()
        text = _TRAILING_JUNK_RE.sub("", text).strip()
    text = _SPACES_RE.sub(" ", text)
    text = text.strip(" \t,.;:!?—–-«»\"'")
    if not text:
        return "Напоминание"
    text = text[0].upper() + text[1:]
    if len(text) > MAX_TEXT_LENGTH:
        text = text[: MAX_TEXT_LENGTH - 1].rstrip() + "…"
    return text


def parse(raw: str, now: datetime) -> Parsed | None:
    """Return a reminder or None when the phrase holds no time at all."""
    work = normalize(raw)
    if not work:
        return None

    repeat, work = _detect_repeat(work)

    relative = _detect_relative(work, now)
    if relative is not None:
        moment, work = relative
        detected = _detect_time(work)
        if detected is not None:
            work = detected[1]
        return Parsed(text=clean_text(work), when=moment)

    spec, work = _detect_date(work)
    detected = _detect_time(work)
    hour, minute = (DEFAULT_HOUR, 0) if detected is None else detected[0]
    if detected is not None:
        work = detected[1]
    time_assumed = detected is None

    if repeat is None and spec is None and detected is None:
        return None

    body = clean_text(work)

    if repeat is not None:
        repeat = replace(repeat, hour=hour, minute=minute)
        return Parsed(
            text=body,
            when=repeat.next_after(now),
            repeat=repeat,
            time_assumed=time_assumed,
        )

    when = _combine(spec, now, hour, minute)
    return Parsed(text=body, when=when, repeat=None, time_assumed=time_assumed)


__all__ = [
    "ALL_WEEKDAYS",
    "DEFAULT_HOUR",
    "Parsed",
    "Recurrence",
    "clean_text",
    "make_recurrence",
    "normalize",
    "parse",
    "repeat_days",
]
