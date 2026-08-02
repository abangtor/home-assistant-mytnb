"""Data coordinator for myTNB."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    CONF_API_KEY_ID,
    CONF_CORE_X_API_KEY,
    CONF_DEVICE_DESC,
    CONF_DEVICE_ID,
    CONF_FCM_TOKEN,
    CONF_IDENTITY_X_API_KEY,
    CONF_PUBLIC_KEY_XML,
    CONF_SCAN_INTERVAL_MINUTES,
    CONF_VERSION_CODE,
    DEFAULT_APP_VERSION,
    DEFAULT_OS_VERSION,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL_MINUTES,
    DOMAIN,
    MIN_SCAN_INTERVAL_MINUTES,
)
from .mytnb_api.client import MyTNBClient
from .mytnb_api.exceptions import MyTNBError


class MyTNBCoordinator(DataUpdateCoordinator[list[dict[str, Any]]]):
    """Fetch read-only myTNB account summaries."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize the coordinator."""

        super().__init__(
            hass,
            logger=logging.getLogger(__name__),
            name=DOMAIN,
            update_interval=scan_interval_from_options(entry.options),
            config_entry=entry,
        )
        self.config_entry = entry
        self.client = client_from_config(entry.data)

    async def _async_update_data(self) -> list[dict[str, Any]]:
        """Fetch all linked account summaries."""

        try:
            return await self.hass.async_add_executor_job(self.client.get_summaries)
        except MyTNBError as exc:
            raise UpdateFailed(str(exc)) from exc


def client_from_config(data: dict[str, Any]) -> MyTNBClient:
    """Create a myTNB client from a Home Assistant config entry."""

    return MyTNBClient(
        username=data[CONF_USERNAME],
        password=data[CONF_PASSWORD],
        device_id=data.get(CONF_DEVICE_ID) or None,
        fcm_token=data.get(CONF_FCM_TOKEN) or None,
        app_version=data.get("app_version", DEFAULT_APP_VERSION),
        version_code=data.get(CONF_VERSION_CODE, "1491"),
        os_version=data.get("os_version", DEFAULT_OS_VERSION),
        device_desc=data.get(CONF_DEVICE_DESC) or "",
        x_api_key=data.get(CONF_CORE_X_API_KEY) or None,
        identity_x_api_key=data.get(CONF_IDENTITY_X_API_KEY) or None,
        api_key_id=data.get(CONF_API_KEY_ID) or None,
        public_key_xml=data.get(CONF_PUBLIC_KEY_XML) or None,
    )


def scan_interval_from_options(options: dict[str, Any]) -> timedelta:
    """Return the configured scan interval, clamped to a conservative minimum."""

    minutes = options.get(CONF_SCAN_INTERVAL_MINUTES, DEFAULT_SCAN_INTERVAL_MINUTES)
    try:
        minutes = int(minutes)
    except (TypeError, ValueError):
        return DEFAULT_SCAN_INTERVAL
    return timedelta(minutes=max(minutes, MIN_SCAN_INTERVAL_MINUTES))
