"""Actions: create, delete and list alarms; snooze and stop a running one."""

from __future__ import annotations

from typing import Any

import probatio

from homeassistant.config_entries import ConfigEntryState, ConfigSubentry
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .config_flow import defaults_for
from .const import (
    ALARM_DEFAULTS,
    CONF_ENABLED,
    CONF_LABEL,
    CONF_TIME,
    CONF_WEEKDAYS,
    DOMAIN,
    SUBENTRY_ALARM,
    WEEKDAYS,
)
from .coordinator import ClockCoordinator

ATTR_CLOCK = "clock"
ATTR_ALARM_ID = "alarm_id"

_CLOCK = {probatio.Optional(ATTR_CLOCK): cv.string}

SCHEMAS = {
    "create": probatio.Schema(
        {
            **_CLOCK,
            probatio.Required(CONF_TIME): cv.time,
            probatio.Optional(CONF_WEEKDAYS, default=[]): [probatio.In(WEEKDAYS)],
            probatio.Optional(CONF_LABEL): cv.string,
        }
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
        "skip_count": c.skip_count(alarm_id),
        "next_ring": ring.isoformat() if ring else None,
    }


def create_alarm(c: ClockCoordinator, at: str, weekdays: list[str], label: str | None) -> str:
    """Add an alarm with the clock's defaults; returns its id."""
    days = [d for d in WEEKDAYS if d in weekdays]
    defaults = {k: v for k, v in defaults_for(c.entry).items() if k in ALARM_DEFAULTS}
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
        alarm_id = create_alarm(c, at, call.data[CONF_WEEKDAYS], call.data.get(CONF_LABEL))
        return {ATTR_ALARM_ID: alarm_id}

    async def delete(call: ServiceCall) -> None:
        c = _find_alarm(hass, call.data[ATTR_ALARM_ID])
        hass.config_entries.async_remove_subentry(c.entry, call.data[ATTR_ALARM_ID])

    async def list_alarms(call: ServiceCall) -> ServiceResponse:
        clocks = [_clock(hass, call)] if ATTR_CLOCK in call.data else _clocks(hass)
        alarms = [describe(c, aid) for c in clocks for aid in c.alarm_ids]
        return {"alarms": sorted(alarms, key=lambda a: a["next_ring"] or "~")}

    async def snooze(call: ServiceCall) -> ServiceResponse:
        return {"snoozed": _clock(hass, call).snooze()}

    async def stop(call: ServiceCall) -> ServiceResponse:
        return {"stopped": _clock(hass, call).stop_alarm()}

    reg = hass.services.async_register
    reg(DOMAIN, "create", create, SCHEMAS["create"], SupportsResponse.OPTIONAL)
    reg(DOMAIN, "delete", delete, SCHEMAS["delete"])
    reg(DOMAIN, "list", list_alarms, SCHEMAS["list"], SupportsResponse.ONLY)
    reg(DOMAIN, "snooze", snooze, SCHEMAS["snooze"], SupportsResponse.OPTIONAL)
    reg(DOMAIN, "stop", stop, SCHEMAS["stop"], SupportsResponse.OPTIONAL)
