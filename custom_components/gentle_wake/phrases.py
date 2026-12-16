"""Spoken numbers in, spoken answers out, in German and English. Pure."""

from __future__ import annotations

from datetime import date, datetime

from .const import WEEKDAYS

# --- numbers -----------------------------------------------------------------------

_DE_UNITS = ["null", "eins", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun",
             "zehn", "elf", "zwölf", "dreizehn", "vierzehn", "fünfzehn", "sechzehn", "siebzehn",
             "achtzehn", "neunzehn"]
_DE_TENS = {20: "zwanzig", 30: "dreißig", 40: "vierzig", 50: "fünfzig"}
_EN_UNITS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
             "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen",
             "eighteen", "nineteen"]
_EN_TENS = {20: "twenty", 30: "thirty", 40: "forty", 50: "fifty"}


def _de_word(n: int) -> str:
    if n < 20:
        return _DE_UNITS[n]
    tens, unit = divmod(n, 10)
    if unit == 0:
        return _DE_TENS[tens * 10]
    return ("ein" if unit == 1 else _DE_UNITS[unit]) + "und" + _DE_TENS[tens * 10]


def _en_word(n: int) -> str:
    if n < 20:
        return _EN_UNITS[n]
    tens, unit = divmod(n, 10)
    return _EN_TENS[tens * 10] + ("" if unit == 0 else "-" + _EN_UNITS[unit])


_WORDS: dict[str, dict[str, int]] = {
    "de": {_de_word(n): n for n in range(60)} | {"ein": 1, "eine": 1, "einen": 1},
    "en": {_en_word(n): n for n in range(60)} | {w.replace("-", " "): n for n in range(60) if "-" in (w := _en_word(n))},
}


def parse_number(text: str | int | None, lang: str) -> int | None:
    """A slot value as a number: digits ("7"), or a number word as speech-to-text writes it."""
    if text is None:
        return None
    if isinstance(text, int):
        return text
    t = text.strip().lower()
    if t.isdigit():
        return int(t)
    return _WORDS.get(lang, {}).get(t)


# --- answers -----------------------------------------------------------------------

_DAYS = {
    "de": ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"],
    "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
}
_MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July", "August",
              "September", "October", "November", "December"]


def clock_time(hour: int, minute: int, lang: str) -> str:
    if lang == "de":
        return f"{hour} Uhr" if minute == 0 else f"{hour}:{minute:02d} Uhr"
    return f"{hour}:{minute:02d}"


def day_phrase(today: date, day: date, lang: str) -> str:
    """By calendar day, as the frontend's relative time counts: "übermorgen" is two dates ahead."""
    delta = (day - today).days
    de = lang == "de"
    if delta == 0:
        return "heute" if de else "today"
    if delta == 1:
        return "morgen" if de else "tomorrow"
    if delta == 2:
        return "übermorgen" if de else "the day after tomorrow"
    name = _DAYS["de" if de else "en"][day.weekday()]
    if delta < 7:
        return f"am {name}" if de else f"on {name}"
    return f"am {name}, {day.day}.{day.month}." if de else f"on {name}, {_MONTHS_EN[day.month - 1]} {day.day}"


def when_phrase(now: datetime, ring: datetime, lang: str) -> str:
    """ "morgen um 6:30 Uhr" / "tomorrow at 6:30"."""
    on = day_phrase(now.date(), ring.date(), lang)
    return f"{on} um {clock_time(ring.hour, ring.minute, 'de')}" if lang == "de" else f"{on} at {clock_time(ring.hour, ring.minute, 'en')}"


def days_phrase(weekdays: list[str], lang: str) -> str:
    """ "werktags", "am Wochenende", "täglich", "montags und mittwochs"; "" for a one-off alarm."""
    de = lang == "de"
    days = [d for d in WEEKDAYS if d in weekdays]
    if not days:
        return ""
    if days == list(WEEKDAYS):
        return "täglich" if de else "every day"
    if days == list(WEEKDAYS[:5]):
        return "werktags" if de else "on weekdays"
    if days == list(WEEKDAYS[5:]):
        return "am Wochenende" if de else "on weekends"
    names = [_DAYS["de" if de else "en"][WEEKDAYS.index(d)] for d in days]
    names = [n.lower() + "s" for n in names] if de else [n + "s" for n in names]
    joined = join(names, lang)
    return joined if de else f"on {joined}"


def join(items: list[str], lang: str) -> str:
    word = " und " if lang == "de" else " and "
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + word + items[-1]


TEXT = {
    "de": {
        "no_clock": "Hier ist kein Wecker eingerichtet.",
        "which_clock": "Ich weiß nicht, welcher Wecker gemeint ist. Frag mich im Raum des Weckers.",
        "bad_time": "Die Uhrzeit habe ich nicht verstanden.",
        "set_once": "Ich wecke dich {when}.",
        "set_repeat": "{Days} wecke ich dich um {time}.",
        "none_at": "Ich habe keinen Wecker um {time}.",
        "enabled": "Der Wecker um {time} ist an.",
        "disabled": "Der Wecker um {time} ist aus.",
        "deleted": "Der Wecker um {time} ist gelöscht.",
        "skipped": "Übersprungen. Der Wecker um {time} klingelt wieder {when}.",
        "skipped_gone": "Übersprungen. Der Wecker um {time} klingelt nicht mehr.",
        "next": "Der nächste Wecker klingelt {when}.",
        "none_set": "Es ist kein Wecker gestellt.",
        "list_one": "Ein Wecker: {items}.",
        "list_many": "{n} Wecker: {items}.",
        "item_at": "{days} um {time}",
        "not_ringing": "Gerade klingelt kein Wecker.",
        "stopped": "Guten Morgen!",
        "snoozed": "Okay, noch {n} Minuten.",
        "no_more_snooze": "Schlummern geht nicht mehr.",
        "sleep_on": "Gute Nacht.",
        "sleep_running": "Die Schlafgeräusche laufen schon.",
        "sleep_no_player": "Dieser Wecker hat keinen Lautsprecher.",
        "sleep_off": "Okay, aus.",
        "sleep_not_running": "Gerade laufen keine Schlafgeräusche.",
    },
    "en": {
        "no_clock": "There is no alarm clock set up here.",
        "which_clock": "I don't know which alarm clock you mean. Ask me in its room.",
        "bad_time": "I didn't catch the time.",
        "set_once": "I'll wake you {when}.",
        "set_repeat": "{Days} I'll wake you at {time}.",
        "none_at": "There is no alarm at {time}.",
        "enabled": "The alarm at {time} is on.",
        "disabled": "The alarm at {time} is off.",
        "deleted": "The alarm at {time} is deleted.",
        "skipped": "Skipped. The alarm at {time} rings again {when}.",
        "skipped_gone": "Skipped. The alarm at {time} will not ring again.",
        "next": "The next alarm rings {when}.",
        "none_set": "No alarm is set.",
        "list_one": "One alarm: {items}.",
        "list_many": "{n} alarms: {items}.",
        "item_at": "{days} at {time}",
        "not_ringing": "No alarm is ringing.",
        "stopped": "Good morning!",
        "snoozed": "Okay, {n} more minutes.",
        "no_more_snooze": "No more snoozing.",
        "sleep_on": "Good night.",
        "sleep_running": "The sleep sounds are already playing.",
        "sleep_no_player": "This alarm clock has no speaker.",
        "sleep_off": "Okay, off.",
        "sleep_not_running": "No sleep sounds are playing.",
    },
}


def say(lang: str, key: str, **values: object) -> str:
    """The answer `key` in `lang`; `{Days}` is `days` with a capital first letter."""
    if "days" in values:
        d = str(values["days"])
        values["Days"] = d[:1].upper() + d[1:]
    return TEXT[lang][key].format(**values)
