"""Home Assistant integration for myTNB."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

    from .coordinator import MyTNBCoordinator

    MyTNBConfigEntry = ConfigEntry[MyTNBCoordinator]


async def async_setup_entry(hass: "HomeAssistant", entry: "MyTNBConfigEntry") -> bool:
    """Set up myTNB from a config entry."""

    from .const import PLATFORMS
    from .coordinator import MyTNBCoordinator

    coordinator = MyTNBCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = coordinator
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: "HomeAssistant", entry: "MyTNBConfigEntry") -> bool:
    """Unload a myTNB config entry."""

    from .const import PLATFORMS

    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_update_listener(hass: "HomeAssistant", entry: "MyTNBConfigEntry") -> None:
    """Reload myTNB when options change."""

    await hass.config_entries.async_reload(entry.entry_id)
