"""Sol-Ark yes/no readings."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import BinarySensorDeviceClass as DC
from homeassistant.components.binary_sensor import (
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import values as v
from .coordinator import Feeds, SolArkConfigEntry
from .entity import SolArkEntity, add_when_reported


@dataclass(frozen=True, kw_only=True)
class SolArkBinaryDescription(BinarySensorEntityDescription):
    """Describes a binary sensor and how to read it."""

    value: Callable[[Feeds], bool | None]
    always: bool = False


_SETTING = EntityCategory.DIAGNOSTIC

BINARY_SENSORS: tuple[SolArkBinaryDescription, ...] = (
    SolArkBinaryDescription(
        key="grid_connected", name="Grid Power Present",
        device_class=DC.POWER, value=v.grid_connected,
    ),
    SolArkBinaryDescription(
        key="grid_relay", name="Grid Relay",
        value=v.boolean("grid", "acRealyStatus"),  # The cloud's own spelling.
    ),
    SolArkBinaryDescription(
        key="inverter_online", name="Inverter Online",
        device_class=DC.CONNECTIVITY, entity_category=_SETTING,
        value=v.boolean("inverter", "status"),
    ),
    SolArkBinaryDescription(
        key="bms_fault", name="Battery Communication Fault",
        device_class=DC.PROBLEM, entity_category=_SETTING,
        value=v.boolean("flow", "bmsCommFaultFlag"),
    ),
    SolArkBinaryDescription(
        key="smart_load", name="Smart Load",
        value=v.boolean("load", "smartLoadStatus"),
    ),
    SolArkBinaryDescription(
        key="peak_shaving", name="Grid Peak Shaving",
        entity_category=_SETTING, value=v.boolean("settings", "gridPeakShaving"),
    ),
    SolArkBinaryDescription(
        key="time_of_use", name="Time of Use",
        entity_category=_SETTING, value=v.boolean("settings", "peakAndVallery"),
    ),
    SolArkBinaryDescription(
        key="grid_charge", name="Grid Charge",
        entity_category=_SETTING, value=v.boolean("settings", "sdChargeOn"),
    ),
    SolArkBinaryDescription(
        key="generator_charge", name="Generator Charge",
        entity_category=_SETTING, value=v.boolean("settings", "genChargeOn"),
    ),
    SolArkBinaryDescription(
        key="solar_sell", name="Solar Sell",
        entity_category=_SETTING, value=v.boolean("settings", "solarSell"),
    ),
    *(
        SolArkBinaryDescription(
            key=f"slot{n}_grid_charge", name=f"Slot {n} Grid Charge",
            entity_category=_SETTING, value=v.boolean("settings", f"time{n}on"),
        )
        for n in range(1, 7)
    ),
)


class SolArkBinarySensor(SolArkEntity, BinarySensorEntity):
    """A Sol-Ark binary sensor."""

    @property
    def is_on(self) -> bool | None:
        """Return the reading."""
        return self._value


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SolArkConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the binary sensors."""
    add_when_reported(
        entry,
        async_add_entities,
        BINARY_SENSORS,
        lambda coordinator, d: SolArkBinarySensor(coordinator, d, d.value),
    )
