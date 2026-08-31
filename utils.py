"""Date and time helpers. All scheduler calculations use Asia/Tokyo."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

JST = ZoneInfo("Asia/Tokyo")
EVENT_TIME = time(hour=22, minute=0, tzinfo=JST)


def next_sunday(day: date) -> date:
    """Return this day's Sunday, or the next Sunday for Monday-Saturday."""
    days_until_sunday = (6 - day.weekday()) % 7
    return day + timedelta(days=days_until_sunday)


def event_start_datetime(event_date: date) -> datetime:
    """Return the event start as an aware JST datetime."""
    return datetime.combine(event_date, time(22, 0), tzinfo=JST)


def discord_timestamp(event_date: date, style: str = "F") -> str:
    """Return a Discord timestamp rendered in each viewer's local timezone."""
    unix_timestamp = int(event_start_datetime(event_date).timestamp())
    return f"<t:{unix_timestamp}:{style}>"


def event_deadlines(event_date: date) -> dict[str, datetime]:
    """Return the four JST deadlines for one event date."""
    wednesday = event_date - timedelta(days=4)
    saturday = event_date - timedelta(days=1)
    return {
        "poll": datetime.combine(wednesday, time(20, 0), tzinfo=JST),
        "reminder": datetime.combine(saturday, time(20, 0), tzinfo=JST),
        "announcement": datetime.combine(saturday, time(22, 0), tzinfo=JST),
        "start": datetime.combine(event_date, EVENT_TIME, tzinfo=JST),
    }


def format_event_date(event_date: date) -> str:
    weekdays = "月火水木金土日"
    return f"{event_date.year}年{event_date.month}月{event_date.day}日（{weekdays[event_date.weekday()]}）"


def format_short_date(event_date: date) -> str:
    weekdays = "月火水木金土日"
    return f"{event_date.month}月{event_date.day}日（{weekdays[event_date.weekday()]}）"
