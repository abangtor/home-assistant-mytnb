"""Config flow for myTNB."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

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
    DEFAULT_SCAN_INTERVAL_MINUTES,
    DOMAIN,
    MIN_SCAN_INTERVAL_MINUTES,
)
from .coordinator import client_from_config
from .mytnb_api.exceptions import MyTNBAuthenticationError, MyTNBError


class MyTNBConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for myTNB."""

    VERSION = 1

    @staticmethod
    def async_get_options_flow(config_entry: config_entries.ConfigEntry) -> config_entries.OptionsFlow:
        """Return the options flow handler."""

        return MyTNBOptionsFlowHandler(config_entry)

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> config_entries.FlowResult:
        """Handle the initial step."""

        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                await _async_validate_input(self.hass, user_input)
            except MyTNBAuthenticationError:
                errors["base"] = "invalid_auth"
            except MyTNBError:
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(user_input[CONF_USERNAME].lower())
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=user_input[CONF_USERNAME], data=user_input)

        return self.async_show_form(
            step_id="user",
            data_schema=_user_schema(user_input),
            errors=errors,
        )


class MyTNBOptionsFlowHandler(config_entries.OptionsFlow):
    """Handle myTNB options."""

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        """Initialize options flow."""

        self.config_entry = config_entry

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> config_entries.FlowResult:
        """Manage polling options."""

        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        return self.async_show_form(step_id="init", data_schema=_options_schema(self.config_entry.options))


async def _async_validate_input(hass: HomeAssistant, data: dict[str, Any]) -> None:
    """Validate credentials and request constants with a read-only account fetch."""

    client = client_from_config(data)
    await hass.async_add_executor_job(client.get_accounts)


def _user_schema(defaults: dict[str, Any] | None = None) -> vol.Schema:
    defaults = defaults or {}
    secret_text = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
    multiline_text = TextSelector(TextSelectorConfig(multiline=True))
    return vol.Schema(
        {
            vol.Required(CONF_USERNAME, default=defaults.get(CONF_USERNAME, "")): str,
            vol.Required(CONF_PASSWORD): secret_text,
            vol.Required(CONF_API_KEY_ID, default=defaults.get(CONF_API_KEY_ID, "")): secret_text,
            vol.Required(CONF_CORE_X_API_KEY, default=defaults.get(CONF_CORE_X_API_KEY, "")): secret_text,
            vol.Optional(CONF_IDENTITY_X_API_KEY, default=defaults.get(CONF_IDENTITY_X_API_KEY, "")): secret_text,
            vol.Optional(CONF_DEVICE_ID, default=defaults.get(CONF_DEVICE_ID, "")): str,
            vol.Optional(CONF_FCM_TOKEN, default=defaults.get(CONF_FCM_TOKEN, "")): str,
            vol.Optional(CONF_VERSION_CODE, default=defaults.get(CONF_VERSION_CODE, "1491")): str,
            vol.Optional("app_version", default=defaults.get("app_version", DEFAULT_APP_VERSION)): str,
            vol.Optional(CONF_DEVICE_DESC, default=defaults.get(CONF_DEVICE_DESC, "")): str,
            vol.Required(CONF_PUBLIC_KEY_XML, default=defaults.get(CONF_PUBLIC_KEY_XML, "")): multiline_text,
        }
    )


def _options_schema(options: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(
                CONF_SCAN_INTERVAL_MINUTES,
                default=options.get(CONF_SCAN_INTERVAL_MINUTES, DEFAULT_SCAN_INTERVAL_MINUTES),
            ): NumberSelector(
                NumberSelectorConfig(
                    min=MIN_SCAN_INTERVAL_MINUTES,
                    max=1440,
                    step=15,
                    mode=NumberSelectorMode.BOX,
                    unit_of_measurement="minutes",
                )
            )
        }
    )
