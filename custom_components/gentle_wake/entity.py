"""Shared entity base: one device per clock, one per alarm below it."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN, SUBENTRY_ALARM
from .coordinator import ClockCoordinator

if TYPE_CHECKING:
    from . import GentleWakeConfigEntry


class ClockEntity(Entity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, coordinator: ClockCoordinator, key: str) -> None:
        self.coordinator = coordinator
        entry = coordinator.entry
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.entry_id)}, name=entry.title)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.coordinator.async_add_listener(self.async_write_ha_state))


class AlarmEntity(ClockEntity):
    def __init__(self, coordinator: ClockCoordinator, alarm_id: str, key: str) -> None:
        super().__init__(coordinator, key)
        self.alarm_id = alarm_id
        entry = coordinator.entry
        self._attr_unique_id = f"{alarm_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, alarm_id)},
            name=entry.subentries[alarm_id].title,
            via_device_id=coordinator.clock_device_id,
        )

    @property
    def available(self) -> bool:
        # A deleted alarm's entities live until the reload that removes them.
        return self.alarm_id in self.coordinator.entry.subentries


def add_alarm_entities(
    entry: GentleWakeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
    build: Callable[[ClockCoordinator, str], Iterable[Entity]],
) -> None:
    """Add `build`'s entities for every alarm, each under its own subentry."""
    for alarm_id, sub in entry.subentries.items():
        if sub.subentry_type == SUBENTRY_ALARM:
            async_add_entities(build(entry.runtime_data, alarm_id), config_subentry_id=alarm_id)
