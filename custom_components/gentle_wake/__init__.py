"""Gentle Wake: wake-up alarms with a light fade and a sound ramp."""

from __future__ import annotations

from pathlib import Path

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .const import CONF_AREA, DOMAIN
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

type GentleWakeConfigEntry = ConfigEntry[ClockCoordinator]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

CARD_URL = f"/{DOMAIN}_frontend"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async_setup_services(hass)
    sounds = await BundledSounds.create(hass)
    hass.data[DOMAIN] = sounds
    hass.async_create_background_task(sounds.async_ensure(), f"{DOMAIN} bundled sounds")
    # Once for the integration, not per clock: sentence triggers are global.
    await async_setup_voice(hass)
    await _async_register_card(hass)
    return True


async def _async_register_card(hass: HomeAssistant) -> None:
    """Serve the card and load it on every dashboard, so it needs no manual resource.

    Only with a frontend (`after_dependencies`): the tests and headless setups have none.
    """
    if "frontend" not in hass.config.components:
        return
    from homeassistant.components.frontend import add_extra_js_url  # noqa: PLC0415
    from homeassistant.components.http import StaticPathConfig  # noqa: PLC0415

    version = (await async_get_integration(hass, DOMAIN)).version
    # No cache headers: the card imports its helpers by a URL without the version.
    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARD_URL, str(Path(__file__).parent / "frontend"), cache_headers=False)]
    )
    add_extra_js_url(hass, f"{CARD_URL}/gentle-wake-card.js?v={version}")


async def async_setup_entry(hass: HomeAssistant, entry: GentleWakeConfigEntry) -> bool:
    coordinator = await ClockCoordinator.create(hass, entry)
    await coordinator.async_load_folder()
    await coordinator.async_load_free_days()
    # Registered here, before the alarms' devices that point at it with via_device_id.
    dev_reg = dr.async_get(hass)
    clock = dev_reg.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, entry.entry_id)}, name=entry.title
    )
    if clock.area_id is None and (area := entry.data.get(CONF_AREA)):
        # A new clock goes into its area; after that, the device's area is the user's to change.
        clock = dev_reg.async_update_device(clock.id, area_id=area) or clock
    coordinator.clock_device_id = clock.id
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    coordinator.start()
    entry.async_on_unload(coordinator.shutdown)
    entry.async_on_unload(entry.add_update_listener(_async_entry_updated))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: GentleWakeConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: GentleWakeConfigEntry) -> None:
    await ClockCoordinator.remove_store(hass, entry)


async def _async_entry_updated(hass: HomeAssistant, entry: GentleWakeConfigEntry) -> None:
    """Reload when alarms were added or removed or the clock changed; else just recompute.

    Toggling or retiming an alarm through its entities updates the subentry too, and a
    reload for that would recreate every entity of the clock.
    """
    if entry.runtime_data.needs_reload():
        hass.config_entries.async_schedule_reload(entry.entry_id)
    else:
        entry.runtime_data.refresh()
