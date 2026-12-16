"""Alarm time."""

from __future__ import annotations

from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import GentleWakeConfigEntry
from .const import CONF_TIME
from .entity import AlarmEntity, add_alarm_entities


async def async_setup_entry(
    hass: HomeAssistant, entry: GentleWakeConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    add_alarm_entities(entry, async_add_entities, lambda c, aid: [AlarmTime(c, aid, "time")])


class AlarmTime(AlarmEntity, TimeEntity):
    _attr_icon = "mdi:clock-outline"

    @property
    def native_value(self) -> time:
        return time.fromisoformat(self.coordinator.alarm(self.alarm_id)[CONF_TIME])

    async def async_set_value(self, value: time) -> None:
        self.coordinator.update_alarm(self.alarm_id, **{CONF_TIME: value.replace(microsecond=0).isoformat()})
