from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from pathlib import Path

from aiogram import Bot
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramRetryAfter,
)

from app import texts
from app.config import Settings
from app.db import Database, Reminder
from app.keyboards import alert as alert_keyboard
from app.timeutil import from_epoch, get_zone, to_epoch

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 5
RETRY_DELAY = 60
MISSED_AFTER = 180
CLEANUP_EVERY = 24 * 3600
KEEP_FINISHED_FOR = 30 * 86400


class Scheduler:
    """Ticks every few seconds, delivers due reminders, reschedules repeats."""

    def __init__(self, bot: Bot, db: Database, settings: Settings) -> None:
        self._bot = bot
        self._db = db
        self._settings = settings
        self._stop = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self._heartbeat_warned = False
        self._last_cleanup = 0.0

    async def start(self) -> None:
        self._task = asyncio.create_task(self._run(), name="scheduler")

    async def stop(self) -> None:
        self._stop.set()
        if self._task is not None:
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def _run(self) -> None:
        log.info("scheduler started, tick=%ss", self._settings.tick_seconds)
        while not self._stop.is_set():
            started = time.monotonic()
            try:
                await self.tick()
            except Exception:
                log.exception("scheduler tick failed")
            self._heartbeat()
            elapsed = time.monotonic() - started
            await self._pause(max(1.0, self._settings.tick_seconds - elapsed))

    async def _pause(self, seconds: float) -> None:
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._stop.wait(), timeout=seconds)

    async def tick(self, now: int | None = None) -> None:
        now_ts = int(time.time()) if now is None else now
        if now_ts - self._last_cleanup >= CLEANUP_EVERY:
            self._last_cleanup = now_ts
            removed = await self._db.purge_old(now_ts - KEEP_FINISHED_FOR)
            if removed:
                log.info("purged %s old reminders", removed)

        for reminder in await self._db.claim_due(now_ts):
            try:
                await self.deliver(reminder, now_ts)
            except Exception:
                log.exception("failed to handle reminder %s", reminder.id)

    async def deliver(self, reminder: Reminder, now_ts: int) -> None:
        timezone = await self._db.get_timezone(reminder.user_id) or self._settings.default_timezone
        zone = get_zone(timezone, self._settings.default_timezone)
        now_local = from_epoch(now_ts, zone)
        missed = now_ts - reminder.next_run_at

        text = texts.render_alert(reminder, now_local, missed_seconds=missed)
        try:
            await self._bot.send_message(
                reminder.chat_id, text, reply_markup=alert_keyboard(reminder)
            )
        except TelegramRetryAfter as exc:
            delay = max(int(exc.retry_after), 5)
            log.warning("rate limited on reminder %s, retry in %ss", reminder.id, delay)
            await self._db.fail(reminder.id, retry_at=now_ts + delay)
            return
        except (TelegramForbiddenError, TelegramBadRequest) as exc:
            log.warning("reminder %s undeliverable: %s", reminder.id, exc)
            await self._db.fail(reminder.id, retry_at=None)
            return
        except Exception:
            attempts = reminder.attempts + 1
            if attempts >= MAX_ATTEMPTS:
                log.error("giving up on reminder %s after %s attempts", reminder.id, attempts)
                await self._db.fail(reminder.id, retry_at=None)
            else:
                log.warning("delivery failed for reminder %s, attempt %s", reminder.id, attempts)
                await self._db.fail(reminder.id, retry_at=now_ts + RETRY_DELAY * attempts)
            return

        recurrence = reminder.recurrence
        if recurrence is None:
            await self._db.complete(reminder.id)
            return
        await self._db.reschedule(reminder.id, to_epoch(recurrence.next_after(now_local)))

    def _heartbeat(self) -> None:
        path: Path = self._settings.heartbeat_path
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(str(int(time.time())), encoding="ascii")
            self._heartbeat_warned = False
        except OSError as exc:
            if not self._heartbeat_warned:
                log.warning("cannot write heartbeat %s: %s", path, exc)
                self._heartbeat_warned = True
