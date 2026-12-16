"""Whether a clock's alarm is running (fading in, ringing or snoozed)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import GentleWakeConfigEntry
from .entity import ClockEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: GentleWakeConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([Ringing(entry.runtime_data, "ringing")])


class Ringing(ClockEntity, BinarySensorEntity):
    _attr_icon = "mdi:alarm-light"

    @property
    def is_on(self) -> bool:
        return self.coordinator.ringing

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        run = self.coordinator.alarm_run
        if run is None:
            return {}
        return {"alarm_id": run.alarm_id, "phase": run.state.phase.value, "snoozes": run.state.snoozes}
