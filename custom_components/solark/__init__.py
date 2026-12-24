"""Sol-Ark Cloud: every reading that MySolArk has for an inverter."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import SolArkClient, discover_api_url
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
    MIN_SCAN_INTERVAL,
    PLATFORMS,
)
from .coordinator import SolArkConfigEntry, SolArkCoordinator


async def async_setup_entry(hass: HomeAssistant, entry: SolArkConfigEntry) -> bool:
    """Set up a plant."""
    config = {**entry.data, **entry.options}
    session = async_get_clientsession(hass)
    base_url = config.get(CONF_BASE_URL) or DEFAULT_BASE_URL
    api_url = config.get(CONF_API_URL) or DEFAULT_API_URL
    if config.get(CONF_AUTO_DISCOVER_API, DEFAULT_AUTO_DISCOVER_API):
        api_url = await discover_api_url(session, base_url) or api_url

    client = SolArkClient(
        session,
        config[CONF_USERNAME],
        config[CONF_PASSWORD],
        config[CONF_PLANT_ID],
        base_url,
        api_url,
    )
    scan_interval = max(
        MIN_SCAN_INTERVAL, int(config.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
    )
    coordinator = SolArkCoordinator(hass, entry, client, scan_interval)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    entry.async_on_unload(entry.add_update_listener(_async_reload))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_reload(hass: HomeAssistant, entry: SolArkConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: SolArkConfigEntry) -> bool:
    """Unload a plant."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
