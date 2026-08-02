"""Diagnostics support for myTNB."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import REDACT_KEYS


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: ConfigEntry,
) -> dict[str, Any]:
    """Return redacted diagnostics for a config entry."""

    return {
        "entry": async_redact_data(entry.as_dict(), REDACT_KEYS),
        "accounts": len(entry.runtime_data.data or []) if entry.runtime_data else 0,
    }
