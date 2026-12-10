from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_TZ = "Europe/Moscow"


def _load_dotenv(path: Path) -> None:
    """Minimal .env reader for local runs; real env always wins."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ.setdefault(key, value)


def _parse_user_ids(raw: str) -> frozenset[int]:
    ids = set()
    for chunk in raw.replace(";", ",").split(","):
        chunk = chunk.strip()
        if chunk.lstrip("-").isdigit():
            ids.add(int(chunk))
    return frozenset(ids)


@dataclass(frozen=True, slots=True)
class Settings:
    bot_token: str
    default_timezone: str = DEFAULT_TZ
    database_path: Path = Path("data/reminders.db")
    heartbeat_path: Path = Path("/tmp/reminder-bot-heartbeat")
    allowed_user_ids: frozenset[int] = field(default_factory=frozenset)
    tick_seconds: float = 15.0
    log_level: str = "INFO"

    @property
    def access_restricted(self) -> bool:
        return bool(self.allowed_user_ids)


def load_settings(env_file: str | Path | None = None) -> Settings:
    if env_file is not None:
        _load_dotenv(Path(env_file))
    else:
        _load_dotenv(Path(".env"))

    token = os.environ.get("BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("BOT_TOKEN is not set")
    if ":" not in token:
        raise RuntimeError("BOT_TOKEN does not look like a bot token")

    timezone = os.environ.get("DEFAULT_TIMEZONE", DEFAULT_TZ).strip() or DEFAULT_TZ
    try:
        ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise RuntimeError(f"unknown DEFAULT_TIMEZONE: {timezone}") from exc

    try:
        tick_seconds = float(os.environ.get("TICK_SECONDS", "15"))
    except ValueError as exc:
        raise RuntimeError("TICK_SECONDS must be a number") from exc
    tick_seconds = max(1.0, tick_seconds)

    return Settings(
        bot_token=token,
        default_timezone=timezone,
        database_path=Path(os.environ.get("DATABASE_PATH", "data/reminders.db")),
        heartbeat_path=Path(os.environ.get("HEARTBEAT_PATH", "/tmp/reminder-bot-heartbeat")),
        allowed_user_ids=_parse_user_ids(os.environ.get("ALLOWED_USER_IDS", "")),
        tick_seconds=tick_seconds,
        log_level=os.environ.get("LOG_LEVEL", "INFO").upper(),
    )
