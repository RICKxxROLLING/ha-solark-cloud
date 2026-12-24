"""Polls the cloud's feeds, each at its own pace."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import SolArkClient, SolArkError

_LOGGER = logging.getLogger(__name__)

# The inverter reports to the cloud about every five minutes, so a feed that
# fails keeps its last answer this long before its sensors go unavailable.
MIN_KEEP_SECONDS = 600

type SolArkConfigEntry = ConfigEntry[SolArkCoordinator]
type Feeds = dict[str, Any]


@dataclass
class Feed:
    """One address in the cloud and its last good answer."""

    read: Callable[[], Awaitable[Any]]
    interval: float
    data: Any = None
    answered: float | None = None
    tried: float | None = None
    error: str | None = None

    def due(self, now: float) -> bool:
        """Return if it is time to ask again."""
        # Two seconds of slack: the timer does not fire at exact intervals.
        return self.tried is None or now - self.tried >= self.interval - 2

    def current(self, now: float) -> Any:
        """Return the last answer unless it is too old to show."""
        if self.answered is None:
            return None
        if now - self.answered > max(MIN_KEEP_SECONDS, 3 * self.interval):
            return None
        return self.data


class SolArkCoordinator(DataUpdateCoordinator[Feeds]):
    """Collects every feed of a plant and its first inverter."""

    config_entry: SolArkConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: SolArkConfigEntry,
        client: SolArkClient,
        scan_interval: int,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name="Sol-Ark",
            update_interval=timedelta(seconds=scan_interval),
        )
        self.client = client
        self.serial: str | None = None
        plant = f"/api/v1/plant/{client.plant_id}"
        # A plant's "flow" and "realtime" feed the original nine sensors.
        self.feeds: dict[str, Feed] = {
            "flow": Feed(
                lambda: client.get(
                    f"/api/v1/plant/energy/{client.plant_id}/flow",
                    {"date": dt_util.now().strftime("%Y-%m-%d")},
                ),
                scan_interval,
            ),
            "plant": Feed(
                lambda: client.get(f"{plant}/realtime", {"id": client.plant_id}),
                scan_interval,
            ),
            "inverter": Feed(self._read_inverter, max(120, scan_interval)),
        }

    async def _read_inverter(self) -> dict[str, Any]:
        inverters = await self.client.get_inverters()
        if not inverters:
            raise SolArkError("The plant has no inverter")
        if self.serial is None:
            if len(inverters) > 1:
                _LOGGER.warning(
                    "The plant has %s inverters; details are read from the first one",
                    len(inverters),
                )
            self.serial = str(inverters[0]["sn"])
            self._add_inverter_feeds(self.serial)
        for inverter in inverters:
            if str(inverter["sn"]) == self.serial:
                return inverter
        raise SolArkError("The inverter is missing from the plant")

    def _add_inverter_feeds(self, sn: str) -> None:
        get = self.client.get
        fast = self.update_interval.total_seconds() if self.update_interval else 30
        medium = max(120, fast)
        slow = max(900, fast)
        inverter = "/api/v1/inverter"

        def add(name: str, interval: float, path: str, **params: Any) -> None:
            self.feeds[name] = Feed(lambda: get(path, params or None), interval)

        add("grid", fast, f"{inverter}/grid/{sn}/realtime", sn=sn)
        add("battery", medium, f"{inverter}/battery/{sn}/realtime", sn=sn, lan="en")
        add("load", medium, f"{inverter}/load/{sn}/realtime", sn=sn)
        add("input", medium, f"{inverter}/{sn}/realtime/input")
        add("output", medium, f"{inverter}/{sn}/realtime/output")
        add("generator", medium, f"{inverter}/gen/{sn}/realtime", sn=sn)
        add("events", medium, f"/api/v1/plant/{self.client.plant_id}/eventCount")
        add("settings", slow, f"/api/v1/dy/store/{sn}/read", sn=sn)
        add("details", slow, f"{inverter}/{sn}")
        self.feeds["temperatures"] = Feed(
            lambda: get(
                f"{inverter}/{sn}/output/day",
                {
                    "lan": "en",
                    "date": dt_util.now().strftime("%Y-%m-%d"),
                    "column": "dc_temp,igbt_temp",
                },
            ),
            max(300, fast),
        )

    async def _refresh(self, name: str, now: float) -> None:
        feed = self.feeds[name]
        feed.tried = now
        try:
            data = await feed.read()
            if not isinstance(data, (dict, list)) or not data:
                raise SolArkError("Empty answer")
        except SolArkError as err:
            if feed.error is None:
                _LOGGER.debug("Feed %s failed: %s", name, err)
            feed.error = str(err)
            return
        feed.data = data
        feed.answered = time.monotonic()
        feed.error = None

    async def _async_update_data(self) -> Feeds:
        now = time.monotonic()
        if self.serial is None:
            # This also finds out which inverter the other feeds belong to.
            await self._refresh("inverter", now)
        due = [name for name, feed in self.feeds.items() if feed.due(now)]
        await asyncio.gather(*(self._refresh(name, now) for name in due))

        now = time.monotonic()
        data = {name: feed.current(now) for name, feed in self.feeds.items()}
        if data["flow"] is None:
            raise UpdateFailed(self.feeds["flow"].error or "No power flow data")
        return data
