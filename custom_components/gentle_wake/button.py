"""Snooze and stop a clock's running alarm."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import GentleWakeConfigEntry
from .entity import ClockEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: GentleWakeConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    c = entry.runtime_data
    async_add_entities([SnoozeButton(c, "snooze"), StopButton(c, "stop")])


class SnoozeButton(ClockEntity, ButtonEntity):
    _attr_icon = "mdi:alarm-snooze"

    async def async_press(self) -> None:
        self.coordinator.snooze()


class StopButton(ClockEntity, ButtonEntity):
    _attr_icon = "mdi:alarm-off"

    async def async_press(self) -> None:
        self.coordinator.stop_alarm()
