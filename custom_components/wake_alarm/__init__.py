"""Wake Alarm: wake-up alarms with a light fade and a sound ramp."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN
from .coordinator import ClockCoordinator
from .downloads import BundledSounds
from .services import async_setup_services
from .voice import async_setup_voice

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.NUMBER,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TIME,
]

type WakeAlarmConfigEntry = ConfigEntry[ClockCoordinator]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async_setup_services(hass)
    sounds = await BundledSounds.create(hass)
    hass.data[DOMAIN] = sounds
    hass.async_create_background_task(sounds.async_ensure(), f"{DOMAIN} bundled sounds")
    # Once for the integration, not per clock: sentence triggers are global.
    await async_setup_voice(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: WakeAlarmConfigEntry) -> bool:
    coordinator = await ClockCoordinator.create(hass, entry)
    # Registered here, before the alarms' devices that point at it with via_device_id.
    clock = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, entry.entry_id)}, name=entry.title
    )
    coordinator.clock_device_id = clock.id
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    coordinator.start()
    entry.async_on_unload(coordinator.shutdown)
    entry.async_on_unload(entry.add_update_listener(_async_entry_updated))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: WakeAlarmConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: WakeAlarmConfigEntry) -> None:
    await ClockCoordinator.remove_store(hass, entry)


async def _async_entry_updated(hass: HomeAssistant, entry: WakeAlarmConfigEntry) -> None:
    """Reload when alarms were added or removed or the clock changed; else just recompute.

    Toggling or retiming an alarm through its entities updates the subentry too, and a
    reload for that would recreate every entity of the clock.
    """
    if entry.runtime_data.needs_reload():
        hass.config_entries.async_schedule_reload(entry.entry_id)
    else:
        entry.runtime_data.refresh()
