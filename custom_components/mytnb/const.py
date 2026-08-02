"""Constants for the myTNB integration."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.const import Platform

DOMAIN = "mytnb"
PLATFORMS = [Platform.SENSOR]

CONF_API_KEY_ID = "api_key_id"
CONF_CORE_X_API_KEY = "core_x_api_key"
CONF_DEVICE_ID = "device_id"
CONF_DEVICE_DESC = "device_desc"
CONF_FCM_TOKEN = "fcm_token"
CONF_IDENTITY_X_API_KEY = "identity_x_api_key"
CONF_PUBLIC_KEY_XML = "public_key_xml"
CONF_SCAN_INTERVAL_MINUTES = "scan_interval_minutes"
CONF_VERSION_CODE = "version_code"

DEFAULT_APP_VERSION = "4.1.1"
DEFAULT_OS_VERSION = "Android"
DEFAULT_SCAN_INTERVAL_MINUTES = 60
MIN_SCAN_INTERVAL_MINUTES = 15

DEFAULT_SCAN_INTERVAL = timedelta(minutes=DEFAULT_SCAN_INTERVAL_MINUTES)

REDACT_KEYS = {
    CONF_API_KEY_ID,
    CONF_CORE_X_API_KEY,
    CONF_DEVICE_ID,
    CONF_FCM_TOKEN,
    CONF_IDENTITY_X_API_KEY,
    CONF_PUBLIC_KEY_XML,
    "password",
}
