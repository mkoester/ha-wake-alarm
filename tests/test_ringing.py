"""The ring sequence, sleep sounds and services, inside a real Home Assistant with mocked devices."""

import asyncio
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant, SupportsResponse
from homeassistant.helpers import area_registry as ar

from custom_components.gentle_wake.const import ALARM_DEFAULTS, DOMAIN, SLEEP_DEFAULTS, SUBENTRY_ALARM

TZ = ZoneInfo("Europe/Berlin")
PLAYER, LIGHT = "media_player.speaker", "light.lamp"
NATURE = {"media_content_id": "media-source://media_source/local/nature.mp3", "media_content_type": "audio/mpeg"}
BELL = {"media_content_id": "media-source://media_source/local/bell.mp3", "media_content_type": "audio/mpeg"}


def at(d, h, m=0, s=0):
    return datetime(2026, 12, d, h, m, s, tzinfo=TZ)


@pytest.fixture
async def calls(hass: HomeAssistant):
    await hass.config.async_set_time_zone("Europe/Berlin")
    hass.states.async_set(PLAYER, "idle", {"volume_level": 0.3})
    hass.states.async_set(LIGHT, "off", {"supported_color_modes": ["color_temp"]})
    return {
        name: async_mock_service(hass, domain, service)
        for name, (domain, service) in {
            "play": ("media_player", "play_media"),
            "volume": ("media_player", "volume_set"),
            "stop": ("media_player", "media_stop"),
            "light": ("light", "turn_on"),
            "light_off": ("light", "turn_off"),
        }.items()
    }


async def settle(hass):
    """Let the background runner take its turn after a time change or an event."""
    for _ in range(5):
        await hass.async_block_till_done()
        await asyncio.sleep(0)


async def tick(hass, freezer, moment):
    freezer.move_to(moment)
    async_fire_time_changed(hass)
    await settle(hass)


def _alarm(title="Work", **data) -> ConfigSubentryData:
    return ConfigSubentryData(
        subentry_type=SUBENTRY_ALARM,
        title=title,
        unique_id=None,
        data={"label": title, "time": "07:00:00", "enabled": True, **ALARM_DEFAULTS, "sound": NATURE, **data},
    )


async def _setup(hass, *alarms, light=LIGHT, player=PLAYER, presence=None, options=None):
    data = {"area": "bedroom"}
    if presence:
        data["presence"] = presence
    if player:
        data["player"] = player
    if light:
        data["light"] = light
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Bedroom",
        data=data,
        options=options or {**ALARM_DEFAULTS, **SLEEP_DEFAULTS},
        subentries_data=list(alarms),
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _teardown(hass, entry):
    assert await hass.config_entries.async_unload(entry.entry_id)
    await settle(hass)


def ringing(hass):
    return hass.states.get("binary_sensor.bedroom_alarm_running")


async def test_morning_fade_then_stop(hass: HomeAssistant, calls, freezer):
    freezer.move_to(at(14, 21))
    entry = await _setup(hass, _alarm())

    # 06:30, light lead 30 min: the light starts warm at its lowest step.
    await tick(hass, freezer, at(15, 6, 30))
    assert ringing(hass).state == "on"
    assert ringing(hass).attributes["phase"] == "fade"
    assert calls["light"][-1].data == {
        "entity_id": LIGHT, "brightness": 1, "transition": 20.0, "color_temp_kelvin": 2200
    }
    assert calls["play"] == []

    # 06:50, sound lead 10 min: the nature sound starts quietly.
    await tick(hass, freezer, at(15, 6, 50))
    assert calls["play"][-1].data["media_content_id"] == NATURE["media_content_id"]
    assert calls["volume"][-1].data["volume_level"] == 0.05

    # "Wecker aus": sound stops, the volume goes back to what it was, the light stays on.
    light_calls = len(calls["light"])
    await hass.services.async_call("button", "press", {"entity_id": "button.bedroom_stop_alarm"}, blocking=True)
    await settle(hass)
    assert ringing(hass).state == "off"
    assert calls["stop"], "media_stop was not called"
    assert calls["volume"][-1].data["volume_level"] == 0.3
    assert len(calls["light"]) == light_calls
    assert calls["light_off"] == []
    # Tuesday's occurrence is used up: next is Wednesday.
    assert hass.states.get("sensor.work_next_ring").state == at(16, 7).astimezone(ZoneInfo("UTC")).isoformat()
    await _teardown(hass, entry)


async def test_stop_turns_the_light_off_when_asked(hass: HomeAssistant, calls, freezer):
    freezer.move_to(at(14, 21))
    entry = await _setup(hass, _alarm(light_off_at_end=True))
    await tick(hass, freezer, at(15, 6, 30))
    await hass.services.async_call("button", "press", {"entity_id": "button.bedroom_stop_alarm"}, blocking=True)
    await settle(hass)
    assert ringing(hass).state == "off"
    assert [c.data for c in calls["light_off"]] == [{"entity_id": LIGHT}]
    await _teardown(hass, entry)


async def test_escalation_snooze_limit(hass: HomeAssistant, calls, freezer):
    freezer.move_to(at(14, 21))
    entry = await _setup(hass, _alarm(alarm_sound=BELL, max_snoozes=1))
    await tick(hass, freezer, at(15, 6, 30))

    await tick(hass, freezer, at(15, 7, 10))  # escalation 10 min after the alarm time
    assert ringing(hass).attributes["phase"] == "alarm"
    assert calls["play"][-1].data["media_content_id"] == BELL["media_content_id"]
    assert calls["volume"][-1].data["volume_level"] == 0.7
    assert calls["light"][-1].data["brightness"] == 255

    first = await hass.services.async_call(DOMAIN, "snooze", {}, blocking=True, return_response=True)
    await settle(hass)
    assert first == {"snoozed": True}
    assert ringing(hass).attributes["phase"] == "snoozed"
    again = await hass.services.async_call(DOMAIN, "snooze", {}, blocking=True, return_response=True)
    assert again == {"snoozed": False}

    await tick(hass, freezer, at(15, 7, 19, 1))  # 9 min snooze over
    assert ringing(hass).attributes["phase"] == "alarm"
    assert await hass.services.async_call(DOMAIN, "snooze", {}, blocking=True, return_response=True) == {
        "snoozed": False
    }  # limit of one reached

    await tick(hass, freezer, at(15, 7, 49, 2))  # auto-off 30 min after it rang again
    assert ringing(hass).state == "off"
    assert calls["volume"][-1].data["volume_level"] == 0.3
    await _teardown(hass, entry)


async def test_without_light_starts_at_the_sound_lead(hass: HomeAssistant, calls, freezer):
    freezer.move_to(at(14, 21))
    entry = await _setup(hass, _alarm(), light=None)
    await tick(hass, freezer, at(15, 6, 30))
    assert ringing(hass).state == "off"
    await tick(hass, freezer, at(15, 6, 50))
    assert ringing(hass).state == "on"
    assert calls["light"] == []
    await _teardown(hass, entry)


async def test_skipped_occurrence_does_not_ring(hass: HomeAssistant, calls, freezer):
    freezer.move_to(at(14, 21))
    entry = await _setup(hass, _alarm())
    await hass.services.async_call("number", "set_value", {"entity_id": "number.work_skip_next", "value": 1}, blocking=True)
    await tick(hass, freezer, at(15, 6, 30))
    await tick(hass, freezer, at(15, 6, 50))
    assert ringing(hass).state == "off"
    assert calls["light"] == [] and calls["play"] == []
    assert hass.states.get("number.work_skip_next").state == "0"
    assert hass.states.get("sensor.work_next_ring").state == at(16, 7).astimezone(ZoneInfo("UTC")).isoformat()
    await _teardown(hass, entry)


async def test_create_inside_lead_starts_once_and_one_off_disables(
    hass: HomeAssistant, calls, freezer, caplog
):
    freezer.move_to(at(15, 6, 45))
    entry = await _setup(hass)
    resp = await hass.services.async_call(
        DOMAIN, "create", {"time": "07:00:00", "weekdays": []}, blocking=True, return_response=True
    )
    await settle(hass)
    alarm_id = resp["alarm_id"]
    assert entry.subentries[alarm_id].title == "07:00"
    assert ringing(hass).state == "on"  # inside the 30 min lead: starts at once
    assert hass.states.get("switch.07_00_enabled").state == "off"  # a one-off is used up when it starts

    for s in (20, 40):
        await tick(hass, freezer, at(15, 6, 45, s))
    assert "another alarm of this clock is ringing" not in caplog.text

    listed = await hass.services.async_call(DOMAIN, "list", {}, blocking=True, return_response=True)
    assert [a["alarm_id"] for a in listed["alarms"]] == [alarm_id]
    assert listed["alarms"][0]["next_ring"] is None

    await hass.services.async_call(DOMAIN, "delete", {"alarm_id": alarm_id}, blocking=True)
    await settle(hass)
    assert alarm_id not in entry.subentries
    await _teardown(hass, entry)


async def test_repeating_alarm_created_inside_lead_does_not_restart(hass: HomeAssistant, calls, freezer, caplog):
    freezer.move_to(at(15, 6, 45))
    entry = await _setup(hass, _alarm())
    assert ringing(hass).state == "on"
    for s in (20, 40):
        await tick(hass, freezer, at(15, 6, 45, s))
    await hass.services.async_call(DOMAIN, "stop", {}, blocking=True)
    await settle(hass)
    await tick(hass, freezer, at(15, 6, 46))
    assert ringing(hass).state == "off"  # stopped, and not started again for the same morning
    assert "another alarm of this clock is ringing" not in caplog.text
    await _teardown(hass, entry)


async def test_sleep_sounds(hass: HomeAssistant, calls, freezer):
    freezer.move_to(at(14, 22))
    entry = await _setup(hass, _alarm(), options={**ALARM_DEFAULTS, **SLEEP_DEFAULTS, "sleep_sound": NATURE})
    await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.bedroom_sleep_sounds"}, blocking=True)
    await settle(hass)
    assert hass.states.get("switch.bedroom_sleep_sounds").state == "on"
    assert calls["volume"][-1].data["volume_level"] == 0.35
    assert calls["play"][-1].data["media_content_id"] == NATURE["media_content_id"]

    await tick(hass, freezer, at(14, 22, 15))
    assert calls["volume"][-1].data["volume_level"] == 0.2

    await tick(hass, freezer, at(14, 22, 30, 1))  # 30 min: fades out and stops by itself
    assert hass.states.get("switch.bedroom_sleep_sounds").state == "off"
    assert calls["volume"][-1].data["volume_level"] == 0.3
    await _teardown(hass, entry)


async def test_alarm_stops_sleep_sounds(hass: HomeAssistant, calls, freezer):
    freezer.move_to(at(15, 6, 20))
    entry = await _setup(hass, _alarm())
    await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.bedroom_sleep_sounds"}, blocking=True)
    await settle(hass)
    await tick(hass, freezer, at(15, 6, 30))
    assert hass.states.get("switch.bedroom_sleep_sounds").state == "off"
    assert ringing(hass).state == "on"
    await _teardown(hass, entry)


@pytest.mark.parametrize(("features", "seeks"), [(512 | 4 | 2, [1200.0]), (512 | 4, [])])
async def test_random_start_on_a_player_that_can_seek(hass: HomeAssistant, calls, freezer, monkeypatch, features, seeks):
    seek_calls = async_mock_service(hass, "media_player", "media_seek")
    monkeypatch.setattr("custom_components.gentle_wake.runner.random.random", lambda: 0.5)
    freezer.move_to(at(14, 21))
    entry = await _setup(hass, _alarm())
    await tick(hass, freezer, at(15, 6, 50))  # sound starts
    assert seek_calls == []  # duration not known yet
    hass.states.async_set(PLAYER, "playing", {"volume_level": 0.05, "supported_features": features, "media_duration": 3600})
    await tick(hass, freezer, at(15, 6, 50, 20))
    # Needed: sound lead 10 + escalation 10 = 20 min of a 60 min file → 0.5 × 40 min.
    assert [c.data["seek_position"] for c in seek_calls] == seeks
    await tick(hass, freezer, at(15, 6, 50, 40))
    assert len(seek_calls) == len(seeks)  # once per run
    await _teardown(hass, entry)


async def test_bundled_sounds_fill_empty_fields(hass: HomeAssistant, calls, freezer):
    from custom_components.gentle_wake.sounds import Sound

    freezer.move_to(at(14, 21))
    entry = await _setup(hass, _alarm(sound=None))
    bundled = hass.data[DOMAIN]
    bundled.media_key = "local"
    bundled.available = [Sound("rain.mp3", "nature", "0", 1), Sound("bell.mp3", "alarm", "0", 1)]
    await tick(hass, freezer, at(15, 6, 50))
    assert calls["play"][-1].data["media_content_id"] == "media-source://media_source/local/gentle_wake/rain.mp3"
    await tick(hass, freezer, at(15, 7, 10))
    assert calls["play"][-1].data["media_content_id"] == "media-source://media_source/local/gentle_wake/bell.mp3"
    assert entry.runtime_data._state["last_nature_sound"] == "rain.mp3"
    await _teardown(hass, entry)


async def test_light_only_clock_fades_from_the_light_lead_and_has_no_sleep_sounds(hass: HomeAssistant, calls, freezer):
    freezer.move_to(at(14, 21))
    entry = await _setup(hass, _alarm(), player=None)
    assert hass.states.get("switch.bedroom_sleep_sounds") is None

    await tick(hass, freezer, at(15, 6, 30))  # the light lead, 30 min
    assert ringing(hass).state == "on"
    assert calls["light"][-1].data["brightness"] == 1
    await tick(hass, freezer, at(15, 7, 10))  # escalation: full and cold, but nothing to play on
    assert ringing(hass).attributes["phase"] == "alarm"
    assert calls["light"][-1].data == {"entity_id": LIGHT, "brightness": 255, "transition": 0, "color_temp_kelvin": 5000}
    assert (calls["play"], calls["volume"], calls["stop"]) == ([], [], [])
    await _teardown(hass, entry)


async def test_services_for_the_card(hass: HomeAssistant, calls, freezer):
    freezer.move_to(at(14, 21))  # Monday evening
    assert ar.async_get(hass).async_create("Bedroom").id == "bedroom"  # the clock's area id in _setup
    entry = await _setup(hass)

    # Without weekdays, a new alarm takes the clock's default days (Mon–Fri).
    resp = await hass.services.async_call(DOMAIN, "create", {"time": "06:15:00"}, blocking=True, return_response=True)
    await settle(hass)
    aid = resp["alarm_id"]
    assert entry.subentries[aid].data["weekdays"] == ["mon", "tue", "wed", "thu", "fri"]
    assert entry.subentries[aid].title == "06:15"  # no name given: the time

    # The automatic name follows the time; a name of its own (below) does not.
    await hass.services.async_call(DOMAIN, "update", {"alarm_id": aid, "time": "06:20:00"}, blocking=True)
    await settle(hass)
    assert (entry.subentries[aid].title, entry.subentries[aid].data["label"]) == ("06:20", "06:20")

    await hass.services.async_call(
        DOMAIN, "update",
        {"alarm_id": aid, "time": "06:40:00", "weekdays": ["sun", "wed"], "label": "Gym", "enabled": True},
        blocking=True,
    )
    await settle(hass)
    sub = entry.subentries[aid]
    assert (sub.title, sub.data["label"], sub.data["time"], sub.data["weekdays"]) == ("Gym", "Gym", "06:40:00", ["wed", "sun"])

    # The card's quick settings.
    await hass.services.async_call(
        DOMAIN, "update", {"alarm_id": aid, "sound": "random", "light_lead_min": 20, "sound_lead_min": 5}, blocking=True
    )
    await settle(hass)
    assert {k: entry.subentries[aid].data[k] for k in ("sound", "light_lead_min", "sound_lead_min")} == {
        "sound": "random", "light_lead_min": 20, "sound_lead_min": 5
    }

    await hass.services.async_call(DOMAIN, "skip", {"alarm_id": aid, "count": 1}, blocking=True)
    await settle(hass)
    listed = await hass.services.async_call(
        DOMAIN, "list", {"clock": entry.entry_id}, blocking=True, return_response=True
    )
    (alarm,) = listed["alarms"]
    assert alarm["skip_count"] == 1
    assert (alarm["mode"], alarm["sound"], alarm["light_lead_min"], alarm["sound_lead_min"]) == ("wake", "random", 20, 5)
    assert alarm["next_ring"] == at(20, 6, 40).isoformat()  # Wednesday skipped: Sunday
    assert listed["clock"] == {
        "clock_id": entry.entry_id, "name": "Bedroom", "area": "Bedroom", "sounds": None,
        "has_player": True, "has_light": True,
        "next_ring": at(20, 6, 40).isoformat(), "ringing": False, "phase": None, "ringing_alarm_id": None,
    }

    await hass.services.async_call(DOMAIN, "skip", {"alarm_id": aid, "count": 0}, blocking=True)
    await settle(hass)
    listed = await hass.services.async_call(DOMAIN, "list", {"clock": "Bedroom"}, blocking=True, return_response=True)
    assert listed["alarms"][0]["next_ring"] == at(16, 6, 40).isoformat()
    await _teardown(hass, entry)


BED = "binary_sensor.bed_occupancy"


@pytest.mark.parametrize(
    ("state", "rings"),
    [("off", False), ("on", True), ("unavailable", True), (None, True)],  # None: the sensor is gone
)
async def test_presence_gate(hass: HomeAssistant, calls, freezer, state, rings):
    if state is not None:
        hass.states.async_set(BED, state)
    freezer.move_to(at(14, 21))
    entry = await _setup(hass, _alarm(weekdays=[]), presence=BED)  # a one-off, Tuesday 07:00
    await tick(hass, freezer, at(15, 6, 30))
    assert (ringing(hass).state == "on") is rings
    assert bool(calls["light"]) is rings
    # Rung or not, the one-off occurrence is used up.
    assert hass.states.get("switch.work_enabled").state == "off"
    await _teardown(hass, entry)


NATUR = [
    ("media-source://media_source/local/wecker/natur/bach.mp3", "bach"),
    ("media-source://media_source/local/wecker/natur/meer.mp3", "meer"),
]


async def test_random_from_the_sound_folder_never_repeats(hass: HomeAssistant, calls, freezer, monkeypatch):
    async def listing(hass, key, path):
        assert path == "wecker/natur"
        return NATUR

    monkeypatch.setattr("custom_components.gentle_wake.coordinator.async_folder_sounds", listing)
    freezer.move_to(at(14, 21))
    options = {**ALARM_DEFAULTS, **SLEEP_DEFAULTS, "sound_folder": "wecker/natur"}
    entry = await _setup(hass, _alarm(sound="random", weekdays=["tue", "wed"]), options=options)
    played = []
    for day in (15, 16):  # two mornings: the second must not repeat the first
        await tick(hass, freezer, at(day, 6, 50))  # the sound lead starts
        played.append(calls["play"][-1].data["media_content_id"])
        await hass.services.async_call("button", "press", {"entity_id": "button.bedroom_stop_alarm"}, blocking=True)
        await settle(hass)
    assert set(played) == {NATUR[0][0], NATUR[1][0]}
    await _teardown(hass, entry)


async def test_reminder_restores_its_light(hass: HomeAssistant, calls, freezer):
    scene = {s: async_mock_service(hass, "scene", s) for s in ("create", "turn_on", "delete")}
    freezer.move_to(at(14, 21))
    entry = await _setup(hass, _alarm(mode="reminder", blink_s=10))
    await tick(hass, freezer, at(15, 6, 59))
    assert ringing(hass).state == "off"  # no lead: nothing before its time
    await tick(hass, freezer, at(15, 7, 0))
    assert ringing(hass).attributes["phase"] == "alarm"
    assert scene["create"][0].data["snapshot_entities"] == [LIGHT]
    await tick(hass, freezer, at(15, 7, 0, 10))
    assert calls["light_off"], "the light did not blink"
    await hass.services.async_call("button", "press", {"entity_id": "button.bedroom_stop_alarm"}, blocking=True)
    await settle(hass)
    snapshot = f"scene.{scene['create'][0].data['scene_id']}"
    assert [c.data["entity_id"] for c in scene["turn_on"]] == [snapshot]
    await _teardown(hass, entry)


async def test_light_that_cannot_dim_is_switched_not_faded(hass: HomeAssistant, calls, freezer):
    hass.states.async_set(LIGHT, "off", {"supported_color_modes": ["onoff"]})
    freezer.move_to(at(14, 21))
    entry = await _setup(hass, _alarm())
    await tick(hass, freezer, at(15, 6, 30))
    assert ringing(hass).state == "on" and calls["light"] == []  # no fade
    await tick(hass, freezer, at(15, 7, 0))
    assert calls["light"][-1].data == {"entity_id": LIGHT}  # on, without brightness
    await _teardown(hass, entry)


async def test_free_days_calendar(hass: HomeAssistant, calls, freezer):
    events = [
        {"start": "2026-12-15", "end": "2026-12-16", "summary": "Urlaub"},  # Tuesday: a day off
        {"start": "2026-12-16T09:00:00+01:00", "end": "2026-12-16T10:00:00+01:00", "summary": "Zahnarzt"},
    ]

    sick: list[dict] = []

    async def get_events(call):
        assert call.data["entity_id"] == ["calendar.frei", "calendar.krank"]
        return {"calendar.frei": {"events": list(events)}, "calendar.krank": {"events": list(sick)}}

    hass.services.async_register("calendar", "get_events", get_events, supports_response=SupportsResponse.ONLY)
    freezer.move_to(at(14, 21))  # Monday evening
    options = {**ALARM_DEFAULTS, **SLEEP_DEFAULTS, "free_days_calendar": ["calendar.frei", "calendar.krank"]}
    entry = await _setup(
        hass,
        _alarm("Work", weekdays=["mon", "tue", "wed", "thu", "fri"], skip_holidays=True),
        _alarm("Gym", weekdays=["tue"], skip_holidays=False),
        options=options,
    )
    # The vacation Tuesday is skipped; Wednesday's appointment is not a day off (all-day events only).
    assert hass.states.get("sensor.work_next_ring").state == at(16, 7).astimezone(ZoneInfo("UTC")).isoformat()
    # An alarm that does not skip days off ignores the calendar.
    assert hass.states.get("sensor.gym_next_ring").state == at(15, 7).astimezone(ZoneInfo("UTC")).isoformat()

    # Called in sick for Wednesday, in the second calendar: picked up within 30 minutes.
    sick.append({"start": "2026-12-16", "end": "2026-12-17", "summary": "krank"})
    await tick(hass, freezer, at(14, 21, 31))
    assert hass.states.get("sensor.work_next_ring").state == at(17, 7).astimezone(ZoneInfo("UTC")).isoformat()
    await _teardown(hass, entry)
