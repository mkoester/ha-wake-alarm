"""Actions: create, delete and list alarms; snooze and stop a running one."""

from __future__ import annotations

from typing import Any

import probatio

from homeassistant.config_entries import ConfigEntryState, ConfigSubentry
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import area_registry as ar, config_validation as cv, device_registry as dr

from .config_flow import defaults_for
from .const import (
    ALARM_DEFAULTS,
    CONF_AREA,
    CONF_ENABLED,
    CONF_LABEL,
    CONF_LIGHT_LEAD,
    CONF_MODE,
    CONF_SOUND,
    CONF_SOUND_FOLDER,
    CONF_SOUND_LEAD,
    CONF_TIME,
    CONF_WEEKDAYS,
    DOMAIN,
    MODE_WAKE,
    SUBENTRY_ALARM,
    WEEKDAYS,
)
from .coordinator import ClockCoordinator

ATTR_CLOCK = "clock"
ATTR_ALARM_ID = "alarm_id"

_CLOCK = {probatio.Optional(ATTR_CLOCK): cv.string}

ATTR_COUNT = "count"

SCHEMAS = {
    "create": probatio.Schema(
        {
            **_CLOCK,
            probatio.Required(CONF_TIME): cv.time,
            probatio.Optional(CONF_WEEKDAYS): [probatio.In(WEEKDAYS)],
            probatio.Optional(CONF_LABEL): cv.string,
        }
    ),
    "update": probatio.Schema(
        {
            probatio.Required(ATTR_ALARM_ID): cv.string,
            probatio.Optional(CONF_TIME): cv.time,
            probatio.Optional(CONF_WEEKDAYS): [probatio.In(WEEKDAYS)],
            probatio.Optional(CONF_LABEL): cv.string,
            probatio.Optional(CONF_ENABLED): cv.boolean,
            # Quick settings of the card: a media-source id or "random", and the leads in minutes.
            probatio.Optional(CONF_SOUND): cv.string,
            probatio.Optional(CONF_LIGHT_LEAD): probatio.All(probatio.Coerce(int), probatio.Range(0, 90)),
            probatio.Optional(CONF_SOUND_LEAD): probatio.All(probatio.Coerce(int), probatio.Range(0, 60)),
        }
    ),
    "skip": probatio.Schema(
        {probatio.Required(ATTR_ALARM_ID): cv.string, probatio.Required(ATTR_COUNT): probatio.All(int, probatio.Range(0, 30))}
    ),
    "delete": probatio.Schema({probatio.Required(ATTR_ALARM_ID): cv.string}),
    "list": probatio.Schema(_CLOCK),
    "snooze": probatio.Schema(_CLOCK),
    "stop": probatio.Schema(_CLOCK),
}


def _clocks(hass: HomeAssistant) -> list[ClockCoordinator]:
    return [
        e.runtime_data for e in hass.config_entries.async_entries(DOMAIN) if e.state is ConfigEntryState.LOADED
    ]


def _clock(hass: HomeAssistant, call: ServiceCall) -> ClockCoordinator:
    """The named clock, or the only one there is."""
    clocks = _clocks(hass)
    if (wanted := call.data.get(ATTR_CLOCK)) is not None:
        for c in clocks:
            if wanted in (c.entry.entry_id, c.entry.title):
                return c
        raise ServiceValidationError(f"No alarm clock {wanted!r}")
    if len(clocks) != 1:
        raise ServiceValidationError(f"{len(clocks)} alarm clocks: say which one with '{ATTR_CLOCK}'")
    return clocks[0]


def _find_alarm(hass: HomeAssistant, alarm_id: str) -> ClockCoordinator:
    for c in _clocks(hass):
        if alarm_id in c.alarm_ids:
            return c
    raise ServiceValidationError(f"No alarm {alarm_id!r}")


def describe(c: ClockCoordinator, alarm_id: str) -> dict[str, Any]:
    a = c.alarm(alarm_id)
    ring = c.next_ring(alarm_id)
    return {
        "alarm_id": alarm_id,
        "clock": c.entry.title,
        "label": a[CONF_LABEL],
        "time": a[CONF_TIME],
        "weekdays": a[CONF_WEEKDAYS],
        "enabled": a.get(CONF_ENABLED, True),
        "mode": a.get(CONF_MODE, MODE_WAKE),
        # A str (folder file or "random") the card can show; a media selector dict it cannot.
        "sound": a.get(CONF_SOUND) if isinstance(a.get(CONF_SOUND), str) else None,
        "light_lead_min": a.get(CONF_LIGHT_LEAD),
        "sound_lead_min": a.get(CONF_SOUND_LEAD),
        "skip_count": c.skip_count(alarm_id),
        "next_ring": ring.isoformat() if ring else None,
    }


def _area_name(c: ClockCoordinator) -> str | None:
    """The room the clock's device is in (the user may have moved it), else the one it was set up for."""
    hass = c.hass
    device = c.clock_device_id and dr.async_get(hass).async_get(c.clock_device_id)
    area_id = (device.area_id if device else None) or c.entry.data.get(CONF_AREA)
    area = ar.async_get(hass).async_get_area(area_id) if area_id else None
    return area.name if area else None


def describe_clock(c: ClockCoordinator) -> dict[str, Any]:
    run = c.alarm_run
    nxt = c.next_clock_ring()
    return {
        "clock_id": c.entry.entry_id,
        "name": c.entry.title,
        "area": _area_name(c),
        # The sound folder's files for the card's sound list; None without a folder.
        "sounds": (
            [{"id": i, "title": t} for i, t in c.folder_sounds] if c.entry.options.get(CONF_SOUND_FOLDER) else None
        ),
        "has_player": c.has_player,
        "has_light": c.has_light,
        "next_ring": nxt.isoformat() if nxt else None,
        "ringing": c.ringing,
        "phase": run.state.phase.value if run else None,
        "ringing_alarm_id": run.alarm_id if run else None,
    }


def create_alarm(c: ClockCoordinator, at: str, weekdays: list[str] | None, label: str | None) -> str:
    """Add an alarm with the clock's defaults; returns its id. No weekdays given: the default days."""
    defaults = {k: v for k, v in defaults_for(c.entry).items() if k in ALARM_DEFAULTS}
    days = [d for d in WEEKDAYS if d in (defaults[CONF_WEEKDAYS] if weekdays is None else weekdays)]
    label = label or at[:5]
    sub = ConfigSubentry(
        subentry_type=SUBENTRY_ALARM,
        title=label,
        unique_id=None,
        data={**defaults, CONF_LABEL: label, CONF_TIME: at, CONF_WEEKDAYS: days, CONF_ENABLED: True},
    )
    c.hass.config_entries.async_add_subentry(c.entry, sub)
    return sub.subentry_id


def async_setup_services(hass: HomeAssistant) -> None:
    async def create(call: ServiceCall) -> ServiceResponse:
        c = _clock(hass, call)
        at = call.data[CONF_TIME].replace(microsecond=0).isoformat()
        alarm_id = create_alarm(c, at, call.data.get(CONF_WEEKDAYS), call.data.get(CONF_LABEL))
        return {ATTR_ALARM_ID: alarm_id}

    async def update(call: ServiceCall) -> None:
        alarm_id = call.data[ATTR_ALARM_ID]
        c = _find_alarm(hass, alarm_id)
        changes: dict[str, Any] = {}
        if CONF_TIME in call.data:
            changes[CONF_TIME] = call.data[CONF_TIME].replace(microsecond=0).isoformat()
            # A name that is only the old time (the default) follows the new time.
            old = c.alarm(alarm_id)
            if old[CONF_LABEL] == old[CONF_TIME][:5]:
                changes[CONF_LABEL] = changes[CONF_TIME][:5]
        if CONF_WEEKDAYS in call.data:
            changes[CONF_WEEKDAYS] = [d for d in WEEKDAYS if d in call.data[CONF_WEEKDAYS]]
        if label := (call.data.get(CONF_LABEL) or "").strip():
            changes[CONF_LABEL] = label
        for key in (CONF_ENABLED, CONF_SOUND, CONF_LIGHT_LEAD, CONF_SOUND_LEAD):
            if key in call.data:
                changes[key] = call.data[key]
        if changes:
            c.update_alarm(alarm_id, **changes)

    async def skip(call: ServiceCall) -> None:
        alarm_id = call.data[ATTR_ALARM_ID]
        _find_alarm(hass, alarm_id).set_skip_count(alarm_id, call.data[ATTR_COUNT])

    async def delete(call: ServiceCall) -> None:
        c = _find_alarm(hass, call.data[ATTR_ALARM_ID])
        hass.config_entries.async_remove_subentry(c.entry, call.data[ATTR_ALARM_ID])

    async def list_alarms(call: ServiceCall) -> ServiceResponse:
        clocks = [_clock(hass, call)] if ATTR_CLOCK in call.data else _clocks(hass)
        alarms = [describe(c, aid) for c in clocks for aid in c.alarm_ids]
        response: dict[str, Any] = {"alarms": sorted(alarms, key=lambda a: a["next_ring"] or "~")}
        if ATTR_CLOCK in call.data:
            response["clock"] = describe_clock(clocks[0])
        return response

    async def snooze(call: ServiceCall) -> ServiceResponse:
        return {"snoozed": _clock(hass, call).snooze()}

    async def stop(call: ServiceCall) -> ServiceResponse:
        return {"stopped": _clock(hass, call).stop_alarm()}

    reg = hass.services.async_register
    reg(DOMAIN, "create", create, SCHEMAS["create"], SupportsResponse.OPTIONAL)
    reg(DOMAIN, "update", update, SCHEMAS["update"])
    reg(DOMAIN, "skip", skip, SCHEMAS["skip"])
    reg(DOMAIN, "delete", delete, SCHEMAS["delete"])
    reg(DOMAIN, "list", list_alarms, SCHEMAS["list"], SupportsResponse.ONLY)
    reg(DOMAIN, "snooze", snooze, SCHEMAS["snooze"], SupportsResponse.OPTIONAL)
    reg(DOMAIN, "stop", stop, SCHEMAS["stop"], SupportsResponse.OPTIONAL)
