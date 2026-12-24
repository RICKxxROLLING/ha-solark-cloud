"""Constants for the Sol-Ark Cloud integration."""

from __future__ import annotations

from homeassistant.const import Platform

DOMAIN = "solark"

# Entry keys match HammondAutomationHub/HomeAssistant_SolArk 5.x, so an
# existing config entry keeps working when this version replaces it.
CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_PLANT_ID = "plant_id"
CONF_BASE_URL = "base_url"
CONF_API_URL = "api_url"
CONF_AUTO_DISCOVER_API = "auto_discover_api"
CONF_SCAN_INTERVAL = "scan_interval"

DEFAULT_BASE_URL = "https://www.solarkcloud.com"
DEFAULT_API_URL = "https://api.mysolark.com"
DEFAULT_AUTO_DISCOVER_API = True
DEFAULT_SCAN_INTERVAL = 30
MIN_SCAN_INTERVAL = 15

PLATFORMS = [Platform.BINARY_SENSOR, Platform.SENSOR]
