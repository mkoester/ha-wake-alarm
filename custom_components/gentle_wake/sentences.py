"""Voice sentences per language, as conversation sentence triggers. Pure data.

Wildcards are filled by speech-to-text; with Speech-to-Phrase they come from same-named lists
in its custom_sentences (see README). A trigger does not report which alternative of
`(a|b)` matched, so every set of days is its own trigger (`create:<days>`).

There is deliberately no bare "stopp"/"stop": a sentence trigger is global and would shadow
the built-in stop sentences for timers and media.
"""

from __future__ import annotations

from .const import WEEKDAYS

# The wildcard names per language: hour, minute, count.
SLOTS = {
    "de": {"hour": "stunde", "minute": "minute", "count": "anzahl"},
    "en": {"hour": "hour", "minute": "minute", "count": "count"},
}

# Days of a new alarm: trigger suffix → (weekdays, how they are said per language).
_DAYS: dict[str, tuple[list[str], dict[str, str]]] = {
    "once": ([], {"de": "[morgen]", "en": "[tomorrow]"}),
    "weekdays": (list(WEEKDAYS[:5]), {"de": "werktags", "en": "on weekdays"}),
    "weekend": (list(WEEKDAYS[5:]), {"de": "am wochenende", "en": "on [the] weekends"}),
    "daily": (list(WEEKDAYS), {"de": "(täglich|jeden tag)", "en": "every day"}),
    **{
        day: ([day], {"de": de, "en": f"on {en}"})
        for day, de, en in zip(
            WEEKDAYS,
            ["montags", "dienstags", "mittwochs", "donnerstags", "freitags", "samstags", "sonntags"],
            ["mondays", "tuesdays", "wednesdays", "thursdays", "fridays", "saturdays", "sundays"],
            strict=True,
        )
    },
}

CREATE_DAYS: dict[str, list[str]] = {f"create:{k}": days for k, (days, _) in _DAYS.items()}

_CREATE = {
    "de": ["weck mich <days> um {stunde} uhr [{minute}]", "stell [mir] [den|einen] wecker <days> auf {stunde} uhr [{minute}]"],
    "en": ["wake me [up] <days> at {hour} [{minute}]", "set [an|the] alarm <days> for {hour} [{minute}]"],
}

_FIXED: dict[str, dict[str, list[str]]] = {
    "de": {
        "enable": ["(schalte|mach) den wecker um {stunde} uhr [{minute}] (an|ein)", "wecker um {stunde} uhr [{minute}] (an|ein)"],
        "disable": ["(schalte|mach) den wecker um {stunde} uhr [{minute}] aus", "wecker um {stunde} uhr [{minute}] aus"],
        "delete": ["lösch[e] den wecker um {stunde} uhr [{minute}]"],
        "skip_next": ["überspring[e] den nächsten wecker"],
        "skip_at": ["überspring[e] den wecker um {stunde} uhr [{minute}] [die nächsten {anzahl} male]"],
        "query_next": ["wann klingelt [mein|der] wecker", "wann werde ich geweckt"],
        "query_list": ["welche wecker (sind gestellt|habe ich)"],
        "stop": ["wecker (aus|stopp)", "ich bin wach"],
        "snooze": ["[wecker] schlummern", "noch [ein paar] minuten"],
        "sleep_on": ["(spiel|starte) [die] schlafgeräusche", "schlafgeräusche an"],
        "sleep_off": ["[mach die] schlafgeräusche aus", "schlafgeräusche stopp"],
    },
    "en": {
        "enable": ["turn on the alarm at {hour} [{minute}]"],
        "disable": ["turn off the alarm at {hour} [{minute}]"],
        "delete": ["delete the alarm at {hour} [{minute}]"],
        "skip_next": ["skip the next alarm"],
        "skip_at": ["skip the alarm at {hour} [{minute}] [the next {count} times]"],
        "query_next": ["when does my alarm (ring|go off)", "when will i be woken up"],
        "query_list": ["(which|what) alarms are set", "what alarms do i have"],
        "stop": ["stop [the] alarm", "i am awake"],
        "snooze": ["snooze [the alarm]", "a few more minutes"],
        "sleep_on": ["(play|start) [the] sleep sounds", "sleep sounds on"],
        "sleep_off": ["stop [the] sleep sounds", "sleep sounds off"],
    },
}


def triggers(lang: str) -> dict[str, list[str]]:
    """Trigger id → sentences for `lang`; English for a language without sentences."""
    lang = lang if lang in _FIXED else "en"
    out = {
        f"create:{k}": [s.replace("<days>", said[lang]) for s in _CREATE[lang]] for k, (_, said) in _DAYS.items()
    }
    return out | _FIXED[lang]


def sentence_language(hass_language: str) -> str:
    """ "de-DE" → "de"; anything without sentences → "en"."""
    base = hass_language.split("-")[0].lower()
    return base if base in _FIXED else "en"
