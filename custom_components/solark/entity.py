"""What the sensors and binary sensors share."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity, EntityDescription
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import Feeds, SolArkConfigEntry, SolArkCoordinator


class SolArkEntity(CoordinatorEntity[SolArkCoordinator]):
    """A reading of the inverter."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: SolArkCoordinator,
        description: EntityDescription,
        read: Callable[[Feeds], Any],
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._read = read
        self._value = read(coordinator.data)
        # Unique ids and the device match version 5.x: history depends on them.
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{description.key}"
        version = (coordinator.data.get("inverter") or {}).get("version") or {}
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name="SolArk",
            manufacturer="SolArk",
            serial_number=coordinator.serial,
            sw_version=version.get("masterVer"),
        )

    @property
    def available(self) -> bool:
        """Return if the cloud has a recent value."""
        return super().available and self._value is not None

    @callback
    def _handle_coordinator_update(self) -> None:
        if self.coordinator.last_update_success:
            self._value = self._read(self.coordinator.data)
        super()._handle_coordinator_update()


def add_when_reported(
    entry: SolArkConfigEntry,
    add_entities: AddEntitiesCallback,
    descriptions: Iterable[Any],
    create: Callable[[SolArkCoordinator, Any], Entity],
) -> None:
    """Add an entity once the inverter first reports a value for it."""
    coordinator = entry.runtime_data
    waiting = {description.key: description for description in descriptions}

    @callback
    def add_new() -> None:
        if not coordinator.last_update_success:
            return
        ready = [
            description
            for description in waiting.values()
            if description.always or description.value(coordinator.data) is not None
        ]
        for description in ready:
            del waiting[description.key]
        if ready:
            add_entities(create(coordinator, description) for description in ready)

    add_new()
    entry.async_on_unload(coordinator.async_add_listener(add_new))
