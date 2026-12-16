"""How many of an alarm's next occurrences to skip."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import GentleWakeConfigEntry
from .entity import AlarmEntity, add_alarm_entities


async def async_setup_entry(
    hass: HomeAssistant, entry: GentleWakeConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    add_alarm_entities(entry, async_add_entities, lambda c, aid: [SkipCount(c, aid, "skip_count")])


class SkipCount(AlarmEntity, NumberEntity):
    _attr_icon = "mdi:debug-step-over"
    _attr_native_min_value = 0
    _attr_native_max_value = 30
    _attr_native_step = 1
    _attr_mode = NumberMode.BOX

    @property
    def native_value(self) -> int:
        return self.coordinator.skip_count(self.alarm_id)

    async def async_set_native_value(self, value: float) -> None:
        self.coordinator.set_skip_count(self.alarm_id, int(value))
