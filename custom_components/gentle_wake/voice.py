"""Voice control: conversation sentence triggers, registered once for the integration.

Sentence triggers rather than custom_sentences + intents, because Speech-to-Phrase trains
only on what `conversation/sentences/list` returns, and that is the trigger sentences.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import time
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import CALLBACK_TYPE, Context, HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.script import ScriptRunResult
from homeassistant.helpers.trigger import async_initialize_triggers, async_validate_trigger_config
from homeassistant.util import dt as dt_util

from .const import CONF_AREA, CONF_ENABLED, CONF_TIME, CONF_WEEKDAYS, DOMAIN
from .coordinator import ClockCoordinator
from .phrases import clock_time, days_phrase, join, parse_number, say, when_phrase
from .schedule import next_occurrence
from .sentences import CREATE_DAYS, SLOTS, sentence_language, triggers
from .services import create_alarm

_LOGGER = logging.getLogger(__name__)


async def async_setup_voice(hass: HomeAssistant) -> CALLBACK_TYPE | None:
    lang = sentence_language(hass.config.language)
    configs = await async_validate_trigger_config(
        hass, [{"platform": "conversation", "id": tid, "command": s} for tid, s in triggers(lang).items()]
    )

    async def action(run_variables: Mapping[str, Any], context: Context | None = None) -> ScriptRunResult:
        trigger = run_variables["trigger"]
        answer = handle(hass, lang, trigger["id"], trigger.get("slots") or {}, trigger.get("device_id"), trigger.get("satellite_id"))
        return ScriptRunResult(conversation_response=answer, service_response=None, variables={})

    def log(level: int, msg: str, **kwargs: Any) -> None:
        _LOGGER.log(level, msg, **kwargs)

    return await async_initialize_triggers(hass, configs, action, DOMAIN, "Gentle Wake voice", log)


# --- which clock --------------------------------------------------------------------


def _clocks(hass: HomeAssistant) -> list[ClockCoordinator]:
    return [e.runtime_data for e in hass.config_entries.async_entries(DOMAIN) if e.state is ConfigEntryState.LOADED]


def _area_of(hass: HomeAssistant, device_id: str | None, satellite_id: str | None) -> str | None:
    if satellite_id and (ent := er.async_get(hass).async_get(satellite_id)) and ent.area_id:
        return ent.area_id
    if device_id and (dev := dr.async_get(hass).async_get(device_id)):
        return dev.area_id
    return None


def _clock_here(hass: HomeAssistant, device_id: str | None, satellite_id: str | None) -> ClockCoordinator | None:
    """The clock in the satellite's room; without one, the only clock there is."""
    clocks = _clocks(hass)
    if (area := _area_of(hass, device_id, satellite_id)) is not None:
        for c in clocks:
            if c.entry.data[CONF_AREA] == area:
                return c
    return clocks[0] if len(clocks) == 1 else None


# --- handling -----------------------------------------------------------------------


def _time_slot(slots: Mapping[str, Any], lang: str) -> time | None:
    names = SLOTS[lang]
    h = parse_number(slots.get(names["hour"]), lang)
    m = parse_number(slots.get(names["minute"]), lang) if slots.get(names["minute"]) else 0
    if h is None or m is None or not (0 <= h <= 23 and 0 <= m <= 59):
        return None
    return time(h, m)


def _alarms_at(c: ClockCoordinator, at: time) -> list[str]:
    return sorted(aid for aid in c.alarm_ids if time.fromisoformat(c.alarm(aid)[CONF_TIME]) == at)


def handle(
    hass: HomeAssistant, lang: str, trigger_id: str, slots: Mapping[str, Any], device_id: str | None, satellite_id: str | None
) -> str:
    clocks = _clocks(hass)
    if not clocks:
        return say(lang, "no_clock")
    here = _clock_here(hass, device_id, satellite_id)
    now = dt_util.now()

    # Questions work across every clock when the room is unknown.
    if trigger_id in ("query_next", "query_list"):
        return _query(lang, trigger_id, [here] if here else clocks, now)
    # Stop and snooze go to whichever clock rings if the room is unknown.
    if trigger_id in ("stop", "snooze"):
        targets = [here] if here else [c for c in clocks if c.ringing]
        if not targets or not targets[0].ringing:
            return say(lang, "not_ringing")
        c = targets[0]
        if trigger_id == "stop":
            c.stop_alarm()
            return say(lang, "stopped")
        minutes = int(c.alarm_run.plan.snooze.total_seconds() // 60) if c.alarm_run else 0
        return say(lang, "snoozed", n=minutes) if c.snooze() else say(lang, "no_more_snooze")

    if here is None:
        return say(lang, "which_clock")
    c = here

    if trigger_id == "sleep_on":
        if not c.has_player:
            return say(lang, "sleep_no_player")
        if c.sleep_sounds_on:
            return say(lang, "sleep_running")
        c.start_sleep_sounds()
        return say(lang, "sleep_on")
    if trigger_id == "sleep_off":
        if not c.sleep_sounds_on:
            return say(lang, "sleep_not_running")
        c.stop_sleep_sounds()
        return say(lang, "sleep_off")

    if trigger_id == "skip_next":
        return _skip(lang, c, now, _next_alarm(c), 1)

    at = _time_slot(slots, lang)
    if at is None:
        return say(lang, "bad_time")
    spoken = clock_time(at.hour, at.minute, lang)

    if trigger_id in CREATE_DAYS:
        return _create(lang, c, now, at, CREATE_DAYS[trigger_id])

    matches = _alarms_at(c, at)
    if not matches:
        return say(lang, "none_at", time=spoken)
    match trigger_id:
        case "enable" | "disable":
            for aid in matches:
                c.update_alarm(aid, **{CONF_ENABLED: trigger_id == "enable"})
            return say(lang, "enabled" if trigger_id == "enable" else "disabled", time=spoken)
        case "delete":
            for aid in matches:
                hass.config_entries.async_remove_subentry(c.entry, aid)
            return say(lang, "deleted", time=spoken)
        case "skip_at":
            count = parse_number(slots.get(SLOTS[lang]["count"]), lang) or 1
            return _skip(lang, c, now, matches[0], count, also=matches[1:])
    _LOGGER.error("Unknown voice trigger %s", trigger_id)
    return say(lang, "bad_time")


def _create(lang: str, c: ClockCoordinator, now, at: time, days: list[str]) -> str:
    spoken = clock_time(at.hour, at.minute, lang)
    same = [aid for aid in _alarms_at(c, at) if c.alarm(aid)[CONF_WEEKDAYS] == days]
    if same:  # the same alarm exists: switch it on rather than adding a duplicate
        for aid in same:
            c.update_alarm(aid, **{CONF_ENABLED: True})
    else:
        label = f"{at.strftime('%H:%M')} {days_phrase(days, lang)}".strip()
        create_alarm(c, at.isoformat(), days, label)
    if days:
        return say(lang, "set_repeat", days=days_phrase(days, lang), time=spoken)
    ring = next_occurrence(now, at, frozenset())
    return say(lang, "set_once", when=when_phrase(now, ring, lang))


def _next_alarm(c: ClockCoordinator) -> str | None:
    rings = [(r, aid) for aid in c.alarm_ids if (r := c.next_ring(aid)) is not None]
    return min(rings)[1] if rings else None


def _skip(lang: str, c: ClockCoordinator, now, alarm_id: str | None, count: int, also: list[str] = ()) -> str:
    if alarm_id is None:
        return say(lang, "none_set")
    for aid in (alarm_id, *also):
        c.set_skip_count(aid, c.skip_count(aid) + count)
    at = time.fromisoformat(c.alarm(alarm_id)[CONF_TIME])
    spoken = clock_time(at.hour, at.minute, lang)
    ring = c.next_ring(alarm_id)
    if ring is None:
        return say(lang, "skipped_gone", time=spoken)
    return say(lang, "skipped", time=spoken, when=when_phrase(now, ring, lang))


def _query(lang: str, trigger_id: str, clocks: list[ClockCoordinator], now) -> str:
    rings = sorted((r, c, aid) for c in clocks for aid in c.alarm_ids if (r := c.next_ring(aid)) is not None)
    if not rings:
        return say(lang, "none_set")
    if trigger_id == "query_next":
        return say(lang, "next", when=when_phrase(now, rings[0][0], lang))
    items = []
    for ring, c, aid in rings:
        a = c.alarm(aid)
        days = days_phrase(a[CONF_WEEKDAYS], lang)
        items.append(
            say(lang, "item_at", days=days, time=clock_time(ring.hour, ring.minute, lang)) if days else when_phrase(now, ring, lang)
        )
    if len(items) == 1:
        return say(lang, "list_one", items=items[0])
    return say(lang, "list_many", n=len(items), items=join(items, lang))

