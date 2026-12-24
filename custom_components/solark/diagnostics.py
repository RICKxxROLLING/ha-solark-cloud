"""Diagnostics: every raw answer, without what identifies the owner."""

from __future__ import annotations

import time
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .const import CONF_PASSWORD, CONF_PLANT_ID, CONF_USERNAME
from .coordinator import SolArkConfigEntry

PRIVATE = {
    CONF_PASSWORD, CONF_PLANT_ID, CONF_USERNAME,
    "address", "alias", "email", "gatewayVO", "gsn", "id", "installer", "lat",
    "lon", "master", "name", "phone", "plant", "plantId", "serial", "sn", "stationId",
    "thumbUrl", "user", "userId",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: SolArkConfigEntry
) -> dict[str, Any]:
    """Return the feeds and how old each one is."""
    coordinator = entry.runtime_data
    now = time.monotonic()
    result = {
        "options": async_redact_data(dict(entry.options), PRIVATE),
        "feeds": {
            name: {
                "age_seconds": None if feed.answered is None else round(now - feed.answered),
                "error": feed.error,
                "data": async_redact_data(feed.data, PRIVATE),
            }
            for name, feed in coordinator.feeds.items()
        },
    }
    return _mask(result, [coordinator.serial, coordinator.client.plant_id])


def _mask(value: Any, secrets: list[str | None]) -> Any:
    """Remove the serial and plant id from text such as error messages."""
    if isinstance(value, dict):
        return {key: _mask(item, secrets) for key, item in value.items()}
    if isinstance(value, list):
        return [_mask(item, secrets) for item in value]
    if isinstance(value, int) and str(value) in secrets:
        return "**REDACTED**"
    if isinstance(value, str):
        for secret in filter(None, secrets):
            value = value.replace(secret, "**REDACTED**")
    return value
