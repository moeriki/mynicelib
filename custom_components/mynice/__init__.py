"""MyNice Gate (Nice IT4WIFI) integration."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .coordinator import MyNiceConfigEntry, MyNiceCoordinator

PLATFORMS: list[Platform] = [Platform.BUTTON, Platform.COVER]


async def async_setup_entry(hass: HomeAssistant, entry: MyNiceConfigEntry) -> bool:
    coordinator = MyNiceCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    if coordinator.data is None:
        raise ConfigEntryNotReady("Gate did not report a status")

    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: MyNiceConfigEntry) -> bool:
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        await entry.runtime_data.async_shutdown()
    return unload_ok
