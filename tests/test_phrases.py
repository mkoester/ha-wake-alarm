from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from custom_components.gentle_wake.phrases import clock_time, day_phrase, days_phrase, parse_number, when_phrase
from custom_components.gentle_wake.sentences import CREATE_DAYS, sentence_language, triggers

MON = date(2026, 12, 14)


@pytest.mark.parametrize(
    ("text", "lang", "n"),
    [("7", "de", 7), ("sieben", "de", 7), ("einundzwanzig", "de", 21), ("dreißig", "de", 30),
     ("ein", "de", 1), ("Neunundfünfzig", "de", 59), ("forty-five", "en", 45), ("forty five", "en", 45),
     ("zwölf", "en", None), ("", "de", None), (None, "de", None)],
)
def test_parse_number(text, lang, n):
    assert parse_number(text, lang) == n


@pytest.mark.parametrize(
    ("day", "de", "en"),
    [(14, "heute", "today"), (15, "morgen", "tomorrow"), (16, "übermorgen", "the day after tomorrow"),
     (18, "am Freitag", "on Friday"), (23, "am Mittwoch, 23.12.", "on Wednesday, December 23")],
)
def test_day_phrase_counts_calendar_days(day, de, en):
    assert day_phrase(MON, date(2026, 12, day), "de") == de
    assert day_phrase(MON, date(2026, 12, day), "en") == en


def test_when_and_time():
    tz = ZoneInfo("Europe/Berlin")
    now, ring = datetime(2026, 12, 14, 21, tzinfo=tz), datetime(2026, 12, 15, 6, 30, tzinfo=tz)
    assert when_phrase(now, ring, "de") == "morgen um 6:30 Uhr"
    assert when_phrase(now, ring, "en") == "tomorrow at 6:30"
    assert clock_time(7, 0, "de") == "7 Uhr"


@pytest.mark.parametrize(
    ("days", "de", "en"),
    [([], "", ""), (["mon", "tue", "wed", "thu", "fri"], "werktags", "on weekdays"),
     (["sat", "sun"], "am Wochenende", "on weekends"), (["wed", "mon"], "montags und mittwochs", "on Mondays and Wednesdays")],
)
def test_days_phrase(days, de, en):
    assert days_phrase(days, "de") == de
    assert days_phrase(days, "en") == en


def test_sentences_cover_both_languages_alike_and_never_bare_stop():
    assert triggers("de").keys() == triggers("en").keys()
    assert set(CREATE_DAYS) <= triggers("de").keys()
    for lang in ("de", "en"):
        for sentences in triggers(lang).values():
            assert not {"stopp", "stop"} & set(sentences)
    assert sentence_language("de-DE") == "de" and sentence_language("fr") == "en"
