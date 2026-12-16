"""Alarm on/off, and a clock's sleep sounds."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import GentleWakeConfigEntry
from .const import CONF_ENABLED
from .entity import AlarmEntity, ClockEntity, add_alarm_entities


async def async_setup_entry(
    hass: HomeAssistant, entry: GentleWakeConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    if entry.runtime_data.has_player:  # sleep sounds need something to play them
        async_add_entities([SleepSounds(entry.runtime_data, "sleep_sounds")])
    add_alarm_entities(entry, async_add_entities, lambda c, aid: [AlarmEnabledSwitch(c, aid, "enabled")])


class AlarmEnabledSwitch(AlarmEntity, SwitchEntity):
    _attr_icon = "mdi:alarm"

    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.alarm(self.alarm_id).get(CONF_ENABLED, True))

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.coordinator.update_alarm(self.alarm_id, **{CONF_ENABLED: True})

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.coordinator.update_alarm(self.alarm_id, **{CONF_ENABLED: False})


class SleepSounds(ClockEntity, SwitchEntity):
    """On starts the fading falling-asleep sound; off stops it and restores the volume."""

    _attr_icon = "mdi:sleep"

    @property
    def is_on(self) -> bool:
        return self.coordinator.sleep_sounds_on

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.coordinator.start_sleep_sounds()

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.coordinator.stop_sleep_sounds()
