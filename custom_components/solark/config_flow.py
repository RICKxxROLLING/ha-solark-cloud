"""Set up and change a Sol-Ark plant."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import SolArkAuthError, SolArkClient, SolArkError, discover_api_url
from .const import (
    CONF_API_URL,
    CONF_AUTO_DISCOVER_API,
    CONF_BASE_URL,
    CONF_PASSWORD,
    CONF_PLANT_ID,
    CONF_SCAN_INTERVAL,
    CONF_USERNAME,
    DEFAULT_API_URL,
    DEFAULT_AUTO_DISCOVER_API,
    DEFAULT_BASE_URL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MIN_SCAN_INTERVAL,
)


def _connection_fields(current: dict[str, Any]) -> dict[Any, Any]:
    def default(key: str, fallback: Any) -> Any:
        return current.get(key, fallback)

    return {
        vol.Optional(
            CONF_AUTO_DISCOVER_API,
            default=default(CONF_AUTO_DISCOVER_API, DEFAULT_AUTO_DISCOVER_API),
        ): bool,
        vol.Optional(CONF_BASE_URL, default=default(CONF_BASE_URL, DEFAULT_BASE_URL)): str,
        vol.Optional(CONF_API_URL, default=default(CONF_API_URL, DEFAULT_API_URL)): str,
        vol.Optional(
            CONF_SCAN_INTERVAL,
            default=default(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
        ): vol.All(vol.Coerce(int), vol.Range(min=MIN_SCAN_INTERVAL, max=3600)),
    }


async def _check(hass: HomeAssistant, data: dict[str, Any]) -> str | None:
    """Return an error key, or None if the plant can be read."""
    session = async_get_clientsession(hass)
    api_url = data[CONF_API_URL]
    if data[CONF_AUTO_DISCOVER_API]:
        api_url = await discover_api_url(session, data[CONF_BASE_URL]) or api_url
    client = SolArkClient(
        session,
        data[CONF_USERNAME],
        data[CONF_PASSWORD],
        data[CONF_PLANT_ID],
        data[CONF_BASE_URL],
        api_url,
    )
    try:
        await client.login()
    except SolArkAuthError:
        return "auth_failed"
    except SolArkError:
        return "cannot_connect"
    try:
        return None if await client.get_inverters() else "no_inverter"
    except SolArkError:
        return "cannot_connect"


class SolArkConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a plant."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the account and the plant."""
        errors: dict[str, str] = {}
        if user_input is not None:
            plant_id = user_input[CONF_PLANT_ID]
            await self.async_set_unique_id(f"{user_input[CONF_USERNAME]}_{plant_id}")
            self._abort_if_unique_id_configured()
            if error := await _check(self.hass, user_input):
                errors["base"] = error
            else:
                return self.async_create_entry(title=f"SolArk {plant_id}", data=user_input)

        given = user_input or {}
        schema = vol.Schema(
            {
                vol.Required(CONF_USERNAME, default=given.get(CONF_USERNAME, vol.UNDEFINED)): str,
                vol.Required(CONF_PASSWORD): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
                vol.Required(CONF_PLANT_ID, default=given.get(CONF_PLANT_ID, vol.UNDEFINED)): str,
                **_connection_fields(given),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> SolArkOptionsFlow:
        """Return the options flow."""
        return SolArkOptionsFlow()


class SolArkOptionsFlow(OptionsFlow):
    """Change how the cloud is read."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the connection settings."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        current = {**self.config_entry.data, **self.config_entry.options}
        return self.async_show_form(
            step_id="init", data_schema=vol.Schema(_connection_fields(current))
        )
