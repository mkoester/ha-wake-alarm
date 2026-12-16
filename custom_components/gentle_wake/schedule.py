"""When an alarm rings next. Pure: no Home Assistant imports, no clock reads.

Weekdays are ints, Monday = 0 … Sunday = 6, as `date.weekday()` returns them.
An empty weekday set means a one-off alarm.
"""

from __future__ import annotations

from collections.abc import Container, Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from itertools import islice
from typing import Any

# A weekly alarm with holiday skipping finds a ring day well inside a year;
# the bound only guarantees termination for a pathological holiday calendar.
SEARCH_DAYS = 400


def ring_time(day: date, at: time, now: datetime) -> datetime:
    """`at` on `day` in `now`'s time zone, as a real instant.

    A wall time that does not exist (inside a spring-forward gap) moves
    forward by the gap: 02:30 on the change day rings at 03:30. The round
    trip through UTC matters for comparisons as well: Python compares two
    datetimes sharing one tzinfo by wall time, ignoring their offsets.
    """
    tz = now.tzinfo
    return datetime.combine(day, at, tzinfo=tz).astimezone(UTC).astimezone(tz)


def occurrences(
    now: datetime,
    at: time,
    weekdays: frozenset[int],
    skip_holidays: bool = False,
    holidays: Container[date] = frozenset(),
) -> Iterator[datetime]:
    """Ring times strictly after `now`, earliest first.

    A one-off alarm yields exactly one: today if `at` is still ahead,
    otherwise tomorrow. It ignores holidays, because it was set for a day.
    """
    if not weekdays:
        today = ring_time(now.date(), at, now)
        yield today if today > now else ring_time(now.date() + timedelta(days=1), at, now)
        return
    for offset in range(SEARCH_DAYS):
        day = now.date() + timedelta(days=offset)
        if day.weekday() not in weekdays or (skip_holidays and day in holidays):
            continue
        ring = ring_time(day, at, now)
        if ring > now:
            yield ring


def next_occurrence(
    now: datetime,
    at: time,
    weekdays: frozenset[int],
    skip_holidays: bool = False,
    holidays: Container[date] = frozenset(),
    skip_count: int = 0,
) -> datetime | None:
    """The ring time after skipping the next `skip_count` occurrences.

    None when nothing is left: a one-off alarm with a skip, or no matching day.
    """
    rings = occurrences(now, at, weekdays, skip_holidays, holidays)
    return next(islice(rings, skip_count, None), None)


@dataclass(frozen=True)
class DaysOff:
    """Public holidays and the free-days calendar's days, as one `Container[date]`."""

    holidays: Container[date]
    free: frozenset[date] = frozenset()

    def __contains__(self, day: object) -> bool:
        return day in self.free or day in self.holidays


def _instant_or_day(value: str, tz: tzinfo) -> date | datetime:
    """A calendar event bound: "2026-12-20" (all-day) or an ISO datetime, in `tz`."""
    if len(value) == 10:
        return date.fromisoformat(value)
    moment = datetime.fromisoformat(value)
    return (moment if moment.tzinfo else moment.replace(tzinfo=tz)).astimezone(tz)


def calendar_list(value: Any) -> list[str]:
    """The free-days calendars as stored: a list, or one entity id as a str (before 2026-12-16)."""
    if not value:
        return []
    return [value] if isinstance(value, str) else list(value)


def is_all_day(event: Mapping[str, Any]) -> bool:
    """The calendar API gives an all-day event's bounds as dates, a timed one's as datetimes."""
    return len(event["start"]) == 10


def days_of_events(events: Iterable[Mapping[str, Any]], tz: tzinfo, all_day_only: bool = False) -> frozenset[date]:
    """Every local day an event touches; with `all_day_only`, only all-day events count.

    Ends are exclusive: an all-day event ending on the 22nd covers up to the 21st, and a timed event
    ending at midnight does not touch the next day.
    """
    days: set[date] = set()
    for event in events:
        if all_day_only and not is_all_day(event):
            continue
        start, end = _instant_or_day(event["start"], tz), _instant_or_day(event["end"], tz)
        if isinstance(start, datetime):
            first = start.date()
            last = end.date() if end.time() != time(0) else end.date() - timedelta(days=1)
        else:
            first, last = start, end - timedelta(days=1)
        last = max(last, first)  # an event of zero length still marks its day
        days.update(first + timedelta(days=n) for n in range((last - first).days + 1))
    return frozenset(days)
