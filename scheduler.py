"""Minute-based JST scheduler with restart catch-up behavior."""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta

from discord.ext import tasks

from attendance import AttendanceService
from utils import JST, event_deadlines, next_sunday

logger = logging.getLogger(__name__)


class Scheduler:
    def __init__(self, service: AttendanceService) -> None:
        self.service = service

    def start(self) -> None:
        self._run_loop.start()

    def stop(self) -> None:
        self._run_loop.cancel()

    def is_running(self) -> bool:
        return self._run_loop.is_running()

    @tasks.loop(seconds=60.0, reconnect=True)
    async def _run_loop(self) -> None:
        await self._tick()

    async def _tick(self) -> None:
        now = datetime.now(JST)
        today = now.date()
        # Current and next week's Sunday cover startup after a scheduled time.
        candidates = [next_sunday(today), next_sunday(today + timedelta(days=7))]
        for event_date in dict.fromkeys(candidates):
            deadlines = event_deadlines(event_date)
            if event_date >= today and now >= deadlines["poll"]:
                try:
                    await self.service.create_poll(event_date)
                except Exception:
                    logger.exception("出欠募集の自動処理に失敗しました: event_date=%s", event_date)
            if event_date == today + timedelta(days=1) and now >= deadlines["reminder"]:
                try:
                    event = await self.service.db.get_event(event_date)
                    if event:
                        await self.service.remind(event)
                except Exception:
                    logger.exception("未回答者催促の自動処理に失敗しました: event_date=%s", event_date)
            if event_date == today + timedelta(days=1) and now >= deadlines["announcement"]:
                try:
                    event = await self.service.db.get_event(event_date)
                    if event:
                        await self.service.announce(event)
                except Exception:
                    logger.exception("参加者発表の自動処理に失敗しました: event_date=%s", event_date)
            if event_date == today and now >= deadlines["start"]:
                try:
                    event = await self.service.db.get_event(event_date)
                    if event:
                        await self.service.start_notification(event)
                except Exception:
                    logger.exception("開始通知の自動処理に失敗しました: event_date=%s", event_date)
