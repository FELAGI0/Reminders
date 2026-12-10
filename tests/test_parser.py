from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from app.parser import Recurrence, clean_text, parse

TZ = ZoneInfo("Europe/Moscow")
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=TZ)  # Thursday, noon


def moment(value: str) -> datetime:
    return datetime.fromisoformat(value).replace(tzinfo=TZ)


@pytest.mark.parametrize(
    ("phrase", "text", "when"),
    [
        ("проверить деплой в 18:30", "Проверить деплой", "2026-12-10T18:30"),
        ("позвонить маме завтра в 9 утра", "Позвонить маме", "2026-12-11T09:00"),
        ("проверить логи в 9", "Проверить логи", "2026-12-11T09:00"),
        ("забрать посылку в 6 вечера", "Забрать посылку", "2026-12-10T18:00"),
        ("выпить воды через 30 минут", "Выпить воды", "2026-12-10T12:30"),
        ("позвонить через 2 часа", "Позвонить", "2026-12-10T14:00"),
        ("проверить почту через полчаса", "Проверить почту", "2026-12-10T12:30"),
        ("проверить сборку через 1,5 часа", "Проверить сборку", "2026-12-10T13:30"),
        ("созвон в пятницу в 15:00", "Созвон", "2026-12-11T15:00"),
        ("созвон в четверг в 15:00", "Созвон", "2026-12-10T15:00"),
        ("созвон в четверг в 10:00", "Созвон", "2026-12-17T10:00"),
        ("отчёт 12 декабря в 15:00", "Отчёт", "2026-12-12T15:00"),
        ("продлить домен 12.12.2027 в 15:00", "Продлить домен", "2027-12-12T15:00"),
        ("сдать отчёт 1 января в 10:00", "Сдать отчёт", "2027-01-01T10:00"),
        ("созвон послезавтра в 16:00", "Созвон", "2026-12-12T16:00"),
        ("проверить почту в полдень", "Проверить почту", "2026-12-11T12:00"),
        ("проверить логи в 18.30", "Проверить логи", "2026-12-10T18:30"),
        ("проверить в 12.12", "Проверить", "2026-12-10T12:12"),
        ("оплатить сервер в 21:00 сегодня", "Оплатить сервер", "2026-12-10T21:00"),
        ("в 9 вечера позвонить", "Позвонить", "2026-12-10T21:00"),
        ("в 12 ночи проверить бэкап", "Проверить бэкап", "2026-12-11T00:00"),
        ("напомни, пожалуйста, выключить плиту в 19:05", "Выключить плиту", "2026-12-10T19:05"),
        ("не забыть оплатить хостинг завтра", "Оплатить хостинг", "2026-12-11T09:00"),
        ("созвон 7:30 вечера", "Созвон", "2026-12-10T19:30"),
        ("в 9:00 утра зарядка", "Зарядка", "2026-12-11T09:00"),
        ("на 18:00 забронировать стол", "Забронировать стол", "2026-12-10T18:00"),
    ],
)
def test_parse_single(phrase: str, text: str, when: str) -> None:
    parsed = parse(phrase, NOW)
    assert parsed is not None, phrase
    assert parsed.text == text
    assert parsed.when == moment(when)
    assert parsed.repeat is None


@pytest.mark.parametrize(
    ("phrase", "kind", "days", "hour", "minute", "when"),
    [
        ("каждый день в 8:00 пить воду", "daily", (), 8, 0, "2026-12-11T08:00"),
        ("по будням в 10:00 стендап", "weekly", (0, 1, 2, 3, 4), 10, 0, "2026-12-11T10:00"),
        ("каждую пятницу в 19:00 кино", "weekly", (4,), 19, 0, "2026-12-11T19:00"),
        ("по выходным в 11:00 уборка", "weekly", (5, 6), 11, 0, "2026-12-12T11:00"),
        ("каждый вторник в 09:00 планёрка", "weekly", (1,), 9, 0, "2026-12-15T09:00"),
        ("по понедельникам в 9:00 отчёт", "weekly", (0,), 9, 0, "2026-12-14T09:00"),
        ("ежедневно в 07:30 зарядка", "daily", (), 7, 30, "2026-12-11T07:30"),
        ("каждое утро в 7:15 зарядка", "daily", (), 7, 15, "2026-12-11T07:15"),
    ],
)
def test_parse_repeating(
    phrase: str, kind: str, days: tuple[int, ...], hour: int, minute: int, when: str
) -> None:
    parsed = parse(phrase, NOW)
    assert parsed is not None, phrase
    assert parsed.repeat is not None
    assert parsed.repeat.kind == kind
    assert parsed.repeat.days == days
    assert (parsed.repeat.hour, parsed.repeat.minute) == (hour, minute)
    assert parsed.when == moment(when)


@pytest.mark.parametrize("phrase", ["купить хлеб", "привет", "", "   ", "напомни что-нибудь"])
def test_parse_without_time(phrase: str) -> None:
    assert parse(phrase, NOW) is None


def test_time_is_assumed_when_missing() -> None:
    parsed = parse("напомни завтра", NOW)
    assert parsed is not None
    assert parsed.text == "Напоминание"
    assert parsed.time_assumed is True
    assert parsed.when == moment("2026-12-11T09:00")


def test_recurrence_next_after_skips_to_next_slot() -> None:
    daily = Recurrence(kind="daily", hour=9, minute=0)
    assert daily.next_after(NOW) == moment("2026-12-11T09:00")
    assert daily.next_after(moment("2026-12-10T08:00")) == moment("2026-12-10T09:00")

    monday = Recurrence(kind="weekly", days=(0,), hour=9, minute=0)
    assert monday.next_after(NOW) == moment("2026-12-14T09:00")
    assert monday.next_after(moment("2026-12-13T23:00")) == moment("2026-12-14T09:00")


def test_recurrence_describe() -> None:
    assert Recurrence(kind="daily").describe() == "каждый день"
    assert Recurrence(kind="weekly", days=(0, 1, 2, 3, 4)).describe() == "по будням"
    assert Recurrence(kind="weekly", days=(5, 6)).describe() == "по выходным"
    assert Recurrence(kind="weekly", days=(2,)).describe() == "каждую среду"
    assert Recurrence(kind="weekly", days=(0,)).describe() == "каждый понедельник"
    assert Recurrence(kind="weekly", days=(0, 4)).describe() == "по пн, пт"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  Проверить   логи  ", "Проверить логи"),
        ("напомни мне проверить логи", "Проверить логи"),
        ("проверить логи в", "Проверить логи"),
        ("!!!", "Напоминание"),
    ],
)
def test_clean_text(raw: str, expected: str) -> None:
    assert clean_text(raw) == expected


def test_escaping_happens_in_text_layer_not_parser() -> None:
    parsed = parse("посмотреть <b>отчёт</b> в 18:30", NOW)
    assert parsed is not None
    assert "<b>" in parsed.text
