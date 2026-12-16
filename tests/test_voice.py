"""Voice through the real conversation agent, with a satellite in the bedroom."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from homeassistant.components.conversation import async_converse
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import area_registry as ar, device_registry as dr
from homeassistant.helpers.trigger import async_validate_trigger_config

from custom_components.gentle_wake.const import ALARM_DEFAULTS, DOMAIN, SLEEP_DEFAULTS, SUBENTRY_ALARM
from custom_components.gentle_wake.sentences import triggers

TZ = ZoneInfo("Europe/Berlin")


@pytest.fixture
async def bedroom(hass: HomeAssistant, freezer):
    """German HA, Monday evening, a clock and a satellite in the bedroom."""
    hass.config.language = "de"
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(datetime(2026, 12, 14, 21, tzinfo=TZ))
    for svc in ("play_media", "volume_set", "media_stop"):
        async_mock_service(hass, "media_player", svc)
    hass.states.async_set("media_player.speaker", "idle", {"volume_level": 0.3})
    area = ar.async_get(hass).async_create("Schlafzimmer")
    other = MockConfigEntry(domain="test")
    other.add_to_hass(hass)
    sat = dr.async_get(hass).async_get_or_create(config_entry_id=other.entry_id, identifiers={("test", "sat")})
    dr.async_get(hass).async_update_device(sat.id, area_id=area.id)
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Schlafzimmer",
        data={"area": area.id, "player": "media_player.speaker"},
        options={**ALARM_DEFAULTS, **SLEEP_DEFAULTS},
        subentries_data=[ConfigSubentryData(
            subentry_type=SUBENTRY_ALARM, title="Arbeit", unique_id=None,
            data={"label": "Arbeit", "time": "06:30:00", "enabled": True, **ALARM_DEFAULTS},
        )],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    yield entry, sat.id
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def say(hass, text, device_id=None):
    result = await async_converse(hass, text, None, Context(), "de", device_id=device_id)
    await hass.async_block_till_done()
    return result.response.speech["plain"]["speech"]


async def test_all_sentences_are_valid_triggers(hass: HomeAssistant):
    for lang in ("de", "en"):
        configs = [{"platform": "conversation", "id": k, "command": v} for k, v in triggers(lang).items()]
        assert await async_validate_trigger_config(hass, configs)


async def test_query_next(hass, bedroom):
    entry, sat = bedroom
    assert await say(hass, "wann klingelt mein wecker", sat) == "Der nächste Wecker klingelt morgen um 6:30 Uhr."


async def test_create_once_with_spoken_numbers(hass, bedroom):
    entry, sat = bedroom
    # Speech-to-text without a word list writes words, not digits.
    assert await say(hass, "weck mich um sieben uhr fünfzehn", sat) == "Ich wecke dich morgen um 7:15 Uhr."
    titles = sorted(s.title for s in entry.subentries.values())
    assert titles == ["07:15", "Arbeit"]


async def test_create_weekend_and_list(hass, bedroom):
    entry, sat = bedroom
    assert await say(hass, "weck mich am wochenende um 9 uhr", sat) == "Am Wochenende wecke ich dich um 9 Uhr."
    await hass.async_block_till_done()
    assert await say(hass, "welche wecker sind gestellt", sat) == (
        "2 Wecker: werktags um 6:30 Uhr und am Wochenende um 9 Uhr."
    )
    # Saying it again does not add a duplicate.
    await say(hass, "weck mich am wochenende um 9 uhr", sat)
    await hass.async_block_till_done()
    assert len(entry.subentries) == 2


async def test_skip_and_toggle(hass, bedroom):
    entry, sat = bedroom
    assert await say(hass, "überspring den nächsten wecker", sat) == (
        "Übersprungen. Der Wecker um 6:30 Uhr klingelt wieder übermorgen um 6:30 Uhr."
    )
    assert await say(hass, "schalte den wecker um 6 uhr 30 aus", sat) == "Der Wecker um 6:30 Uhr ist aus."
    await hass.async_block_till_done()
    assert await say(hass, "wann klingelt der wecker", sat) == "Es ist kein Wecker gestellt."
    assert await say(hass, "lösch den wecker um 8 uhr", sat) == "Ich habe keinen Wecker um 8 Uhr."


async def test_stop_when_nothing_rings_and_sleep_sounds(hass, bedroom):
    entry, sat = bedroom
    assert await say(hass, "wecker aus", sat) == "Gerade klingelt kein Wecker."
    assert await say(hass, "schlafgeräusche an", sat) == "Gute Nacht."
    assert await say(hass, "schlafgeräusche an", sat) == "Die Schlafgeräusche laufen schon."
    assert await say(hass, "schlafgeräusche aus", sat) == "Okay, aus."


async def test_without_satellite_the_only_clock_answers(hass, bedroom):
    assert await say(hass, "wann werde ich geweckt") == "Der nächste Wecker klingelt morgen um 6:30 Uhr."


async def test_the_satellites_room_picks_the_clock(hass, bedroom):
    entry, sat = bedroom
    kids = ar.async_get(hass).async_create("Kinderzimmer")
    hass.states.async_set("media_player.kids", "idle", {"volume_level": 0.3})
    second = MockConfigEntry(
        domain=DOMAIN, title="Kinderzimmer", data={"area": kids.id, "player": "media_player.kids"},
        options={**ALARM_DEFAULTS, **SLEEP_DEFAULTS},
        subentries_data=[ConfigSubentryData(
            subentry_type=SUBENTRY_ALARM, title="Schule", unique_id=None,
            data={"label": "Schule", "time": "05:45:00", "enabled": True, **ALARM_DEFAULTS},
        )],
    )
    second.add_to_hass(hass)
    assert await hass.config_entries.async_setup(second.entry_id)
    await hass.async_block_till_done()

    assert await say(hass, "wann klingelt mein wecker", sat) == "Der nächste Wecker klingelt morgen um 6:30 Uhr."
    # No room known: a question covers every clock, a change is refused.
    assert await say(hass, "wann klingelt mein wecker") == "Der nächste Wecker klingelt morgen um 5:45 Uhr."
    assert (await say(hass, "weck mich um 8 uhr")).startswith("Ich weiß nicht, welcher Wecker gemeint ist.")
    await hass.config_entries.async_unload(second.entry_id)


async def test_sleep_sounds_on_a_clock_without_speaker(hass, bedroom):
    flur = ar.async_get(hass).async_create("Flur")
    other = MockConfigEntry(domain="test")
    other.add_to_hass(hass)
    sat = dr.async_get(hass).async_get_or_create(config_entry_id=other.entry_id, identifiers={("test", "flur_sat")})
    dr.async_get(hass).async_update_device(sat.id, area_id=flur.id)
    lamp = MockConfigEntry(
        domain=DOMAIN, title="Flur", data={"area": flur.id, "light": "light.flur"},
        options={**ALARM_DEFAULTS, **SLEEP_DEFAULTS},
    )
    lamp.add_to_hass(hass)
    assert await hass.config_entries.async_setup(lamp.entry_id)
    await hass.async_block_till_done()

    assert await say(hass, "schlafgeräusche an", sat.id) == "Dieser Wecker hat keinen Lautsprecher."
    await hass.config_entries.async_unload(lamp.entry_id)
