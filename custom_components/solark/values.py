"""Reads values out of the cloud's answers."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from homeassistant.util import dt as dt_util

from .coordinator import Feeds

# A live 120 V leg never reads this low; a dead one reads near zero.
GRID_PRESENT_VOLTS = 80.0


def number(value: Any) -> float | None:
    """Return a number, or None: the cloud often sends numbers as text."""
    if value is None or isinstance(value, bool) or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def flag(value: Any) -> bool | None:
    """Return a yes/no value, which the cloud writes in several ways."""
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in ("1", "1.0", "true", "on"):
        return True
    if text in ("0", "0.0", "false", "off"):
        return False
    return None


def pick(feeds: Feeds, *path: str | int) -> Any:
    """Follow a path through nested answers."""
    value: Any = feeds
    for step in path:
        if isinstance(step, int):
            if not isinstance(value, list) or step >= len(value):
                return None
            value = value[step]
        elif isinstance(value, dict):
            value = value.get(step)
        else:
            return None
    return value


def num(*path: str | int) -> Callable[[Feeds], float | None]:
    """Return a reader for a number."""
    return lambda feeds: number(pick(feeds, *path))


def text(*path: str | int) -> Callable[[Feeds], str | None]:
    """Return a reader for text."""

    def read(feeds: Feeds) -> str | None:
        value = pick(feeds, *path)
        return None if value in (None, "") else str(value)

    return read


def boolean(*path: str | int) -> Callable[[Feeds], bool | None]:
    """Return a reader for a yes/no value."""
    return lambda feeds: flag(pick(feeds, *path))


def option(
    choices: dict[int, str], *path: str | int
) -> Callable[[Feeds], str | None]:
    """Return a reader for a numbered state."""

    def read(feeds: Feeds) -> str | None:
        value = number(pick(feeds, *path))
        return None if value is None else choices.get(int(value))

    return read


def pv_power(feeds: Feeds) -> float | None:
    """Return the power of the strings plus any micro-inverters."""
    strings = number(pick(feeds, "flow", "pvPower"))
    micro = number(pick(feeds, "flow", "minPower"))
    if strings is None and micro is None:
        return None
    return (strings or 0.0) + (micro or 0.0)


def battery_power(feeds: Feeds) -> float | None:
    """Return battery power: discharging is positive, charging negative."""
    power = number(pick(feeds, "flow", "battPower"))
    if power is None:
        return None
    return -abs(power) if pick(feeds, "flow", "toBat") else abs(power)


def _grid_direction(feeds: Feeds) -> tuple[float, float] | None:
    power = number(pick(feeds, "flow", "gridOrMeterPower"))
    if power is None:
        return None
    if pick(feeds, "flow", "gridTo"):
        return abs(power), 0.0
    if pick(feeds, "flow", "toGrid"):
        return 0.0, abs(power)
    return (power, 0.0) if power >= 0 else (0.0, -power)


def grid_import(feeds: Feeds) -> float | None:
    """Return the power bought from the grid."""
    direction = _grid_direction(feeds)
    return None if direction is None else direction[0]


def grid_export(feeds: Feeds) -> float | None:
    """Return the power sold to the grid."""
    direction = _grid_direction(feeds)
    return None if direction is None else direction[1]


def energy(field: str) -> Callable[[Feeds], float | None]:
    """Return a reader for the plant's solar energy.

    The inverter list has its own totals, but they differ from the plant's, so
    they can't stand in for them.
    """

    def read(feeds: Feeds) -> float | None:
        value = number(pick(feeds, "plant", field))
        # A lifetime total that reads zero is a glitch. Passing it on would
        # make the energy dashboard count the whole total again.
        if field == "etotal" and not value:
            return None
        return value

    return read


def grid_connected(feeds: Feeds) -> bool | None:
    """Return if the inverter measures voltage on its grid terminals."""
    volts = [
        value
        for phase in pick(feeds, "grid", "vip") or []
        if isinstance(phase, dict)
        and (value := number(phase.get("volt"))) is not None
    ]
    return max(volts) >= GRID_PRESENT_VOLTS if volts else None


def temperature(name: str, index: int) -> Callable[[Feeds], float | None]:
    """Return a reader for the last point of a temperature series."""

    def read(feeds: Feeds) -> float | None:
        infos = pick(feeds, "temperatures", "infos")
        if not isinstance(infos, list):
            return None
        series = next(
            (i for i in infos if name in str(i.get("label", "")).lower()),
            infos[index] if len(infos) == 2 else None,
        )
        records = series.get("records") if series else None
        value = number(records[-1].get("value")) if records else None
        # An inverter without this probe reports about -50 degrees.
        return None if value is None or value <= -50 else value

    return read


def moment(*path: str | int) -> Callable[[Feeds], datetime | None]:
    """Return a reader for a time. The cloud's times are in UTC."""

    def read(feeds: Feeds) -> datetime | None:
        value = pick(feeds, *path)
        parsed = dt_util.parse_datetime(value) if isinstance(value, str) else None
        if parsed is not None and parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return parsed

    return read


def nonzero(read: Callable[[Feeds], float | None]) -> Callable[[Feeds], float | None]:
    """Hide a reading that is zero because the inverter doesn't supply it."""
    return lambda feeds: read(feeds) or None


def load_current(phase: int) -> Callable[[Feeds], float | None]:
    """Return a leg's load current. Some inverters send zero whatever the load."""

    def read(feeds: Feeds) -> float | None:
        current = number(pick(feeds, "load", "vip", phase, "current"))
        power = number(pick(feeds, "load", "vip", phase, "power"))
        return None if not current and power else current

    return read


def ups_power(feeds: Feeds) -> float | None:
    """Return the sum of the legs: the cloud's own total can be ten times too low."""
    legs = [number(pick(feeds, "load", f"upsPowerL{n}")) for n in (1, 2, 3)]
    known = [leg for leg in legs if leg is not None]
    return sum(known) if known else None


def bms_current(feeds: Feeds) -> float | None:
    """Return the BMS current, signed like the inverter's: charging is negative."""
    current = number(pick(feeds, "battery", "bmsCurrent"))
    inverter = number(pick(feeds, "battery", "current"))
    if current is None or not inverter:
        return current
    return abs(current) if inverter > 0 else -abs(current)


def with_second_battery(
    read: Callable[[Feeds], float | None],
) -> Callable[[Feeds], float | None]:
    """Hide a second-battery reading while there is no second battery."""

    def guarded(feeds: Feeds) -> float | None:
        volts = number(pick(feeds, "battery", "batteryVolt2")) or number(
            pick(feeds, "battery", "voltage2")
        )
        return read(feeds) if volts else None

    return guarded
