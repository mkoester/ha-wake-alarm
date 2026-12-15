"""Alarm on/off."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import WakeAlarmConfigEntry
from .const import CONF_ENABLED
from .entity import AlarmEntity, add_alarm_entities


async def async_setup_entry(
    hass: HomeAssistant, entry: WakeAlarmConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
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
