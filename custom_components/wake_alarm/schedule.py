"""When an alarm rings next. Pure: no Home Assistant imports, no clock reads.

Weekdays are ints, Monday = 0 … Sunday = 6, as `date.weekday()` returns them.
An empty weekday set means a one-off alarm.
"""

from __future__ import annotations

from collections.abc import Container, Iterator
from datetime import UTC, date, datetime, time, timedelta
from itertools import islice

# A weekly alarm with holiday skipping finds a ring day well inside a year;
# the bound only guarantees termination for a pathological holiday calendar.
_SEARCH_DAYS = 400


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
    for offset in range(_SEARCH_DAYS):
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
