"""Next ring time: per alarm, and the earliest of a clock."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import GentleWakeConfigEntry
from .entity import AlarmEntity, ClockEntity, add_alarm_entities


async def async_setup_entry(
    hass: HomeAssistant, entry: GentleWakeConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([ClockNextAlarm(entry.runtime_data, "next_alarm")])
    add_alarm_entities(entry, async_add_entities, lambda c, aid: [AlarmNextRing(c, aid, "next_ring")])


class ClockNextAlarm(ClockEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:alarm"

    @property
    def native_value(self) -> datetime | None:
        return self.coordinator.next_clock_ring()


class AlarmNextRing(AlarmEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:alarm"

    @property
    def native_value(self) -> datetime | None:
        return self.coordinator.next_ring(self.alarm_id)
