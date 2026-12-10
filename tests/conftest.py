from __future__ import annotations

import datetime as dt
from datetime import UTC

import pytest
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.types import CallbackQuery, Chat, Message, Update, User
from app.config import Settings
from app.db import Database
from app.main import create_dispatcher


class RecordingSession(BaseSession):
    """Session that answers every API call from memory and records it."""

    def __init__(self) -> None:
        super().__init__()
        self.methods: list = []

    async def close(self) -> None:
        return None

    async def stream_content(self, *args, **kwargs):
        yield b""

    async def make_request(self, bot, method, timeout=None):  # noqa: ASYNC109
        self.methods.append(method)
        name = method.__api_method__
        if name in {"sendMessage", "editMessageText"}:
            return Message(
                message_id=len(self.methods),
                date=dt.datetime.now(UTC),
                chat=Chat(id=getattr(method, "chat_id", 1), type="private"),
                text=getattr(method, "text", None),
            )
        if name == "getMe":
            return User(id=42, is_bot=True, first_name="Test", username="test_bot")
        if name == "getChat":
            return Chat(id=getattr(method, "chat_id", 1), type="private")
        return True

    def calls(self, api_method: str) -> list:
        return [item for item in self.methods if item.__api_method__ == api_method]

    @property
    def sent_texts(self) -> list[str]:
        return [item.text for item in self.calls("sendMessage")]

    @property
    def edited_texts(self) -> list[str]:
        return [item.text for item in self.calls("editMessageText")]


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        bot_token="42:TEST",
        default_timezone="Europe/Moscow",
        database_path=tmp_path / "reminders.db",
        heartbeat_path=tmp_path / "heartbeat",
        tick_seconds=1.0,
    )


@pytest.fixture
async def db(settings: Settings):
    database = Database(settings.database_path)
    await database.connect()
    yield database
    await database.close()


@pytest.fixture
def session() -> RecordingSession:
    return RecordingSession()


@pytest.fixture
async def bot(session: RecordingSession):
    instance = Bot(token="42:TEST", session=session)
    yield instance
    await instance.session.close()


@pytest.fixture
async def dispatcher(settings: Settings, db: Database):
    return create_dispatcher(settings, db)


def make_message(
    text: str,
    *,
    user_id: int = 1,
    chat_id: int = 1,
    chat_type: str = "private",
) -> Message:
    return Message(
        message_id=1,
        date=dt.datetime.now(UTC),
        chat=Chat(id=chat_id, type=chat_type),
        from_user=User(id=user_id, is_bot=False, first_name="Tester"),
        text=text,
    )


def message_update(text: str, **kwargs) -> Update:
    return Update(update_id=1, message=make_message(text, **kwargs))


def callback_update(data: str, *, user_id: int = 1, text: str = "") -> Update:
    return Update(
        update_id=2,
        callback_query=CallbackQuery(
            id="callback-1",
            from_user=User(id=user_id, is_bot=False, first_name="Tester"),
            chat_instance="instance",
            data=data,
            message=make_message(text, user_id=user_id),
        ),
    )
