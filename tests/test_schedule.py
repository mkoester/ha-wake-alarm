from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest

from custom_components.gentle_wake.schedule import DaysOff, calendar_list, days_of_events, next_occurrence, ring_time

TZ = ZoneInfo("Europe/Berlin")
WORKDAYS = frozenset(range(5))
SEVEN = time(7, 0)


def at(y, mo, d, h=0, mi=0):
    return datetime(y, mo, d, h, mi, tzinfo=TZ)


@pytest.mark.parametrize(
    ("now", "weekdays", "expected"),
    [
        # Monday evening: the workday alarm is Tuesday, not Wednesday.
        # The YAML package said "übermorgen" here when its Workday sensors were missing.
        (at(2026, 12, 14, 21), WORKDAYS, at(2026, 12, 15, 7)),
        # Monday early: still today.
        (at(2026, 12, 14, 6, 59), WORKDAYS, at(2026, 12, 14, 7)),
        # Exactly at the ring time it is past: the next one is tomorrow.
        (at(2026, 12, 14, 7), WORKDAYS, at(2026, 12, 15, 7)),
        # Friday evening skips the weekend.
        (at(2026, 12, 18, 21), WORKDAYS, at(2026, 12, 21, 7)),
        # Weekend-only alarm on a Wednesday.
        (at(2026, 12, 16, 12), frozenset({5, 6}), at(2026, 12, 19, 7)),
        # One-off, time still ahead today.
        (at(2026, 12, 14, 6), frozenset(), at(2026, 12, 14, 7)),
        # One-off, time passed: tomorrow, whatever weekday that is.
        (at(2026, 12, 19, 8), frozenset(), at(2026, 12, 20, 7)),
    ],
)
def test_next_occurrence(now, weekdays, expected):
    assert next_occurrence(now, SEVEN, weekdays) == expected


def test_holiday_skipped_only_when_asked():
    holidays = {date(2026, 12, 25)}  # a Friday
    now = at(2026, 12, 24, 21)
    assert next_occurrence(now, SEVEN, WORKDAYS, False, holidays) == at(2026, 12, 25, 7)
    assert next_occurrence(now, SEVEN, WORKDAYS, True, holidays) == at(2026, 12, 28, 7)


def test_one_off_ignores_holidays():
    holidays = {date(2026, 12, 25)}
    now = at(2026, 12, 24, 21)
    assert next_occurrence(now, SEVEN, frozenset(), True, holidays) == at(2026, 12, 25, 7)


def test_skip_count():
    now = at(2026, 12, 14, 21)  # Monday
    assert next_occurrence(now, SEVEN, WORKDAYS, skip_count=1) == at(2026, 12, 16, 7)
    # Skipping 4 from Tuesday passes Tue–Fri and lands on Monday.
    assert next_occurrence(now, SEVEN, WORKDAYS, skip_count=4) == at(2026, 12, 21, 7)


def test_skip_counts_rings_not_holidays():
    holidays = {date(2026, 12, 15)}
    now = at(2026, 12, 14, 21)
    # Tuesday is a holiday, so the one skipped ring is Wednesday's.
    assert next_occurrence(now, SEVEN, WORKDAYS, True, holidays, 1) == at(2026, 12, 17, 7)


def test_skipped_one_off_is_gone():
    assert next_occurrence(at(2026, 12, 14, 6), SEVEN, frozenset(), skip_count=1) is None


def test_no_matching_day():
    start = date(2026, 12, 14).toordinal()
    every_day_off = {date.fromordinal(start + i) for i in range(500)}
    assert next_occurrence(at(2026, 12, 14, 6), SEVEN, WORKDAYS, True, every_day_off) is None


def test_dst_spring_forward_keeps_wall_time():
    # 2027-03-28 is the change to summer time in Germany.
    ring = next_occurrence(at(2027, 3, 27, 21), SEVEN, frozenset({6}))
    assert ring == datetime(2027, 3, 28, 7, tzinfo=TZ)
    assert ring.utcoffset().total_seconds() == 2 * 3600


def test_time_in_dst_gap_moves_forward():
    ring = ring_time(date(2027, 3, 28), time(2, 30), at(2027, 3, 27, 21))
    assert (ring.hour, ring.minute) == (3, 30)
    assert ring.utcoffset().total_seconds() == 2 * 3600


def test_dst_fall_back_keeps_wall_time():
    # 2026-10-25 was the change back to winter time.
    ring = next_occurrence(datetime(2026, 10, 24, 21, tzinfo=TZ), SEVEN, frozenset({6}))
    assert ring == datetime(2026, 10, 25, 7, tzinfo=TZ)
    assert ring.utcoffset().total_seconds() == 3600




def test_days_of_events_all_day_and_timed():
    events = [
        {"start": "2026-12-21", "end": "2026-12-23"},  # all-day, end exclusive: 21st and 22nd
        {"start": "2026-12-28T08:00:00+01:00", "end": "2026-12-28T12:00:00+01:00"},  # part of a day
        {"start": "2027-01-04T22:00:00+01:00", "end": "2027-01-06T00:00:00+01:00"},  # ends at midnight
        {"start": "2027-01-10T23:30:00+00:00", "end": "2027-01-10T23:45:00+00:00"},  # UTC: already the 11th in Berlin
    ]
    assert days_of_events(events, TZ) == {
        date(2026, 12, 21), date(2026, 12, 22), date(2026, 12, 28),
        date(2027, 1, 4), date(2027, 1, 5), date(2027, 1, 11),
    }


def test_days_of_events_all_day_only():
    events = [
        {"start": "2026-12-21", "end": "2026-12-22"},  # vacation day
        {"start": "2026-12-28T08:00:00+01:00", "end": "2026-12-28T09:00:00+01:00"},  # an appointment
    ]
    assert days_of_events(events, TZ, all_day_only=True) == {date(2026, 12, 21)}
    assert days_of_events(events, TZ) == {date(2026, 12, 21), date(2026, 12, 28)}


def test_days_off_joins_holidays_and_calendar():
    off = DaysOff(holidays={date(2026, 12, 25)}, free=frozenset({date(2026, 12, 21)}))
    assert date(2026, 12, 25) in off and date(2026, 12, 21) in off and date(2026, 12, 22) not in off


def test_weekly_alarm_skips_a_vacation_week():
    now = datetime(2026, 12, 18, 21, 0, tzinfo=TZ)  # Friday evening
    vacation = days_of_events([{"start": "2026-12-21", "end": "2026-12-26"}], TZ)  # Mon–Fri
    ring = next_occurrence(now, time(6, 30), frozenset(range(5)), True, DaysOff(frozenset(), vacation))
    assert ring == datetime(2026, 12, 28, 6, 30, tzinfo=TZ)


def test_calendar_list_reads_old_and_new_storage():
    assert calendar_list("calendar.frei") == ["calendar.frei"]  # one calendar, stored as a str
    assert calendar_list(["calendar.a", "calendar.b"]) == ["calendar.a", "calendar.b"]
    assert calendar_list(None) == [] and calendar_list([]) == []
