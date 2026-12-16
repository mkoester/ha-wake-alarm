"""Keys and defaults. No Home Assistant imports, so pure modules can use them."""

from __future__ import annotations

DOMAIN = "gentle_wake"
SUBENTRY_ALARM = "alarm"

# Clock (config entry data; its name is the entry title)
CONF_NAME = "name"
CONF_AREA = "area"
CONF_PLAYER = "player"
CONF_LIGHT = "light"
CONF_PRESENCE = "presence"  # optional gate: absent at the start, the occurrence does not ring
CONF_SHOW_ALL = "show_all"  # form only: list entities from every area
CONF_COUNTRY = "country"
CONF_SUBDIVISION = "subdivision"

# Alarm (subentry data). The clock's options hold the same keys as defaults for new alarms,
# minus the ones that only make sense per alarm (ALARM_ONLY).
CONF_LABEL = "label"
CONF_TIME = "time"
CONF_WEEKDAYS = "weekdays"
CONF_SKIP_HOLIDAYS = "skip_holidays"
CONF_ENABLED = "enabled"
CONF_SOUND = "sound"
CONF_ALARM_SOUND = "alarm_sound"
CONF_LIGHT_LEAD = "light_lead_min"
CONF_SOUND_LEAD = "sound_lead_min"
CONF_ESCALATION = "escalation_min"
CONF_SNOOZE = "snooze_min"
CONF_MAX_SNOOZES = "max_snoozes"
CONF_AUTO_OFF = "auto_off_min"
CONF_VOLUME_START = "volume_start"
CONF_VOLUME_END = "volume_end"
CONF_VOLUME_ALARM = "volume_alarm"
CONF_LIGHT_START = "light_start_pct"
CONF_LIGHT_END = "light_end_pct"
CONF_LIGHT_OFF_AT_END = "light_off_at_end"
CONF_MODE = "mode"  # MODE_WAKE or MODE_REMINDER
CONF_BLINK = "blink_s"  # while ringing, toggle the light every n seconds; 0 = steady
MODE_WAKE = "wake"
MODE_REMINDER = "reminder"

# Form sections: how the alarm form groups its fields. Stored data is flat.
SECTIONS: dict[str, tuple[str, ...]] = {
    "sounds": (CONF_SOUND, CONF_ALARM_SOUND),
    "timing": (CONF_LIGHT_LEAD, CONF_SOUND_LEAD, CONF_ESCALATION, CONF_SNOOZE, CONF_MAX_SNOOZES, CONF_AUTO_OFF),
    "volume": (CONF_VOLUME_START, CONF_VOLUME_END, CONF_VOLUME_ALARM),
    "light": (CONF_LIGHT_START, CONF_LIGHT_END, CONF_LIGHT_OFF_AT_END, CONF_BLINK),
}

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")  # index = date.weekday()

DEFAULT_TIME = "07:00:00"
ALARM_DEFAULTS: dict[str, object] = {
    CONF_WEEKDAYS: list(WEEKDAYS[:5]),
    CONF_SKIP_HOLIDAYS: True,
    CONF_LIGHT_LEAD: 30,
    CONF_SOUND_LEAD: 10,
    CONF_ESCALATION: 10,
    CONF_SNOOZE: 9,
    CONF_MAX_SNOOZES: 3,
    CONF_AUTO_OFF: 30,
    CONF_VOLUME_START: 0.05,
    CONF_VOLUME_END: 0.5,
    CONF_VOLUME_ALARM: 0.7,
    # Alarms stored before the light settings existed use these too. 0.4 % is a light's lowest step (1 of 255).
    CONF_LIGHT_START: 0.4,
    CONF_LIGHT_END: 100,
    CONF_LIGHT_OFF_AT_END: False,
    CONF_MODE: MODE_WAKE,
    CONF_BLINK: 0,
}

# Sleep sounds: per clock, in the clock's options next to the alarm defaults.
CONF_SLEEP_SOUND = "sleep_sound"
# A folder in the media directory ("wecker/natur"): its files become the choices for the wake-up and
# sleep sounds, plus random. Clock option, not per alarm.
CONF_SOUND_FOLDER = "sound_folder"
# Calendar entities: every day an event touches is a day off, like a public holiday. Clock option;
# a list (a single entity id as a str before 2026-12-16, see schedule.calendar_list).
CONF_FREE_DAYS_CALENDAR = "free_days_calendar"
CONF_ALL_DAY_ONLY = "free_days_all_day_only"  # default True: a timed appointment is not a day off
CONF_SLEEP_DURATION = "sleep_duration_min"
CONF_SLEEP_VOLUME_START = "sleep_volume_start"
CONF_SLEEP_VOLUME_END = "sleep_volume_end"
SLEEP_SECTION = {"sleep": (CONF_SLEEP_SOUND, CONF_SLEEP_DURATION, CONF_SLEEP_VOLUME_START, CONF_SLEEP_VOLUME_END)}
SLEEP_DEFAULTS: dict[str, object] = {
    CONF_SLEEP_DURATION: 30,
    CONF_SLEEP_VOLUME_START: 0.35,
    CONF_SLEEP_VOLUME_END: 0.05,
}
