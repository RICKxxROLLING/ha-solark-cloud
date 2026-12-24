"""Sol-Ark sensors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass as DC
from homeassistant.components.sensor import (
    SensorEntity,
    SensorEntityDescription,
)
from homeassistant.components.sensor import SensorStateClass as SC
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfFrequency,
    UnitOfPower,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import values as v
from .coordinator import Feeds, SolArkConfigEntry
from .entity import SolArkEntity, add_when_reported


@dataclass(frozen=True, kw_only=True)
class SolArkSensorDescription(SensorEntityDescription):
    """Describes a sensor and how to read it."""

    value: Callable[[Feeds], Any]
    # True: add the sensor even before the inverter has reported a value.
    always: bool = False


def _sensor(key: str, name: str, value: Callable[[Feeds], Any], **kw: Any):
    return SolArkSensorDescription(key=key, name=name, value=value, **kw)


def _measured(device_class: DC | None, unit: str, digits: int):
    def make(key: str, name: str, value: Callable[[Feeds], Any], **kw: Any):
        return _sensor(
            key,
            name,
            value,
            device_class=device_class,
            native_unit_of_measurement=unit,
            state_class=kw.pop("state_class", SC.MEASUREMENT),
            suggested_display_precision=digits,
            **kw,
        )

    return make


_power = _measured(DC.POWER, UnitOfPower.WATT, 0)
_volts = _measured(DC.VOLTAGE, UnitOfElectricPotential.VOLT, 1)
_amps = _measured(DC.CURRENT, UnitOfElectricCurrent.AMPERE, 1)
_hertz = _measured(DC.FREQUENCY, UnitOfFrequency.HERTZ, 2)
_temp = _measured(DC.TEMPERATURE, UnitOfTemperature.CELSIUS, 1)
_soc = _measured(DC.BATTERY, PERCENTAGE, 0)


def _energy(key: str, name: str, value: Callable[[Feeds], Any], **kw: Any):
    return _sensor(
        key,
        name,
        value,
        device_class=DC.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SC.TOTAL_INCREASING,
        suggested_display_precision=1,
        **kw,
    )


def _phases(feed: str, key: str, name: str, current: Callable[[int], Callable] | None = None):
    """Voltage, current and power of each leg."""
    for i in range(3):
        leg = f"L{i + 1}"
        yield _volts(f"{key}_voltage_l{i + 1}", f"{name} Voltage {leg}", v.num(feed, "vip", i, "volt"))
        yield _amps(f"{key}_current_l{i + 1}", f"{name} Current {leg}",
                    current(i) if current else v.num(feed, "vip", i, "current"))
        yield _power(f"{key}_power_l{i + 1}", f"{name} Power {leg}", v.num(feed, "vip", i, "power"))


def _strings():
    """Each solar input."""
    for i in range(12):
        n = i + 1
        yield _volts(f"pv{n}_voltage", f"PV{n} Voltage", v.num("input", "pvIV", i, "vpv"))
        yield _amps(f"pv{n}_current", f"PV{n} Current", v.num("input", "pvIV", i, "ipv"))
        yield _power(f"pv{n}_power", f"PV{n} Power", v.num("input", "pvIV", i, "ppv"))


_SETTING = {"entity_category": EntityCategory.DIAGNOSTIC}
_LIMIT = {"entity_category": EntityCategory.DIAGNOSTIC, "state_class": None}


def _schedule():
    """The six time-of-use slots, as set on the inverter."""
    for n in range(1, 7):
        yield _sensor(f"slot{n}_start", f"Slot {n} Start", v.text("settings", f"sellTime{n}"), **_SETTING)
        yield _sensor(
            f"slot{n}_soc", f"Slot {n} Battery Target", v.num("settings", f"cap{n}"),
            native_unit_of_measurement=PERCENTAGE, suggested_display_precision=0, **_SETTING,
        )
        yield _power(f"slot{n}_power", f"Slot {n} Power Limit", v.num("settings", f"sellTime{n}Pac"), **_LIMIT)


BATTERY_STATES = {0: "idle", 1: "charging", 2: "discharging"}

SENSORS: tuple[SolArkSensorDescription, ...] = (
    # The original nine. Their keys carry history: do not change them.
    _power("pv_power", "PV Power", v.pv_power, always=True),
    _power("battery_power", "Battery Power", v.battery_power, always=True),
    _power("grid_power", "Grid Power (Net)", v.num("flow", "gridOrMeterPower"), always=True),
    _power("load_power", "Load Power", v.num("flow", "loadOrEpsPower"), always=True),
    _power("grid_import_power", "Grid Import Power", v.grid_import, always=True),
    _power("grid_export_power", "Grid Export Power", v.grid_export, always=True),
    _soc("battery_soc", "Battery SOC", v.num("flow", "soc"), always=True),
    _energy("energy_today", "Energy Today", v.energy("etoday"), always=True),
    _energy("energy_total", "Energy Total", v.energy("etotal"), always=True),
    _energy("energy_month", "Energy This Month", v.num("plant", "emonth")),
    _energy("energy_year", "Energy This Year", v.num("plant", "eyear")),
    # Power flow
    _power("generator_power", "Generator Power", v.num("flow", "genPower")),
    _power("smart_load_power", "Smart Load Power", v.num("flow", "smartLoadPower")),
    _power("ups_load_power", "UPS Load Power", v.num("flow", "upsLoadPower")),
    _power("home_load_power", "Home Load Power", v.num("flow", "homeLoadPower")),
    _power("heat_pump_power", "Heat Pump Power", v.num("flow", "heatPumpPower")),
    # Grid
    *_phases("grid", "grid", "Grid"),
    _hertz("grid_frequency", "Grid Frequency", v.num("grid", "fac")),
    _power("grid_terminal_power", "Grid Terminal Power", v.num("grid", "pac")),
    _sensor(
        "grid_reactive_power", "Grid Reactive Power", v.num("grid", "qac"),
        device_class=DC.REACTIVE_POWER, native_unit_of_measurement="var",
        state_class=SC.MEASUREMENT, suggested_display_precision=0,
    ),
    _sensor(
        "grid_power_factor", "Grid Power Factor", v.num("grid", "pf"),
        device_class=DC.POWER_FACTOR, state_class=SC.MEASUREMENT, suggested_display_precision=2,
    ),
    _power("grid_ct_power", "Grid CT Power", v.num("grid", "limiterTotalPower")),
    _power("grid_ct_power_l1", "Grid CT Power L1", v.num("grid", "limiterPowerArr", 0)),
    _power("grid_ct_power_l2", "Grid CT Power L2", v.num("grid", "limiterPowerArr", 1)),
    _energy("grid_bought_today", "Grid Bought Today", v.num("grid", "etodayFrom")),
    _energy("grid_bought_total", "Grid Bought Total", v.num("grid", "etotalFrom")),
    _energy("grid_sold_today", "Grid Sold Today", v.num("grid", "etodayTo")),
    _energy("grid_sold_total", "Grid Sold Total", v.num("grid", "etotalTo")),
    _sensor("grid_status_code", "Grid Status Code", v.num("grid", "status"),
            suggested_display_precision=0, **_SETTING),
    # Load
    *_phases("load", "load", "Load", v.load_current),
    _hertz("load_frequency", "Load Frequency", v.num("load", "loadFac")),
    _power("ups_power_l1", "UPS Power L1", v.num("load", "upsPowerL1")),
    _power("ups_power_l2", "UPS Power L2", v.num("load", "upsPowerL2")),
    _power("ups_power", "UPS Power", v.ups_power),
    _energy("load_today", "Load Today", v.num("load", "dailyUsed")),
    _energy("load_total", "Load Total", v.num("load", "totalUsed")),
    # Inverter output
    *_phases("output", "inverter", "Inverter"),
    _hertz("inverter_frequency", "Inverter Frequency", v.num("output", "fac")),
    _power("inverter_power", "Inverter Power", v.num("output", "pInv")),
    _power("inverter_ac_power", "Inverter AC Power", v.num("output", "pac")),
    # Solar strings
    *_strings(),
    # Generator
    *_phases("generator", "generator", "Generator"),
    _hertz("generator_frequency", "Generator Frequency", v.num("generator", "genFac")),
    _energy("generator_today", "Generator Today", v.num("generator", "genDaily")),
    _energy("generator_total", "Generator Total", v.num("generator", "genTotal")),
    # Battery
    _volts("battery_voltage", "Battery Voltage", v.num("battery", "voltage")),
    _amps("battery_current", "Battery Current", v.num("battery", "current")),
    _temp("battery_temperature", "Battery Temperature", v.num("battery", "temp")),
    _sensor("battery_status", "Battery Status", v.option(BATTERY_STATES, "battery", "status"),
            device_class=DC.ENUM, options=list(BATTERY_STATES.values())),
    _energy("battery_charge_today", "Battery Charge Today", v.num("battery", "etodayChg")),
    _energy("battery_charge_total", "Battery Charge Total", v.num("battery", "etotalChg")),
    _energy("battery_discharge_today", "Battery Discharge Today", v.num("battery", "etodayDischg")),
    _energy("battery_discharge_total", "Battery Discharge Total", v.num("battery", "etotalDischg")),
    _energy("battery_charge_month", "Battery Charge This Month", v.num("battery", "emonthChg")),
    _energy("battery_charge_year", "Battery Charge This Year", v.num("battery", "eyearChg")),
    _energy("battery_discharge_month", "Battery Discharge This Month", v.num("battery", "emonthDischg")),
    _energy("battery_discharge_year", "Battery Discharge This Year", v.num("battery", "eyearDischg")),
    _soc("bms_soc", "BMS SOC", v.num("battery", "bmsSoc")),
    _volts("bms_voltage", "BMS Voltage", v.num("battery", "bmsVolt")),
    _amps("bms_current", "BMS Current", v.bms_current),
    _temp("bms_temperature", "BMS Temperature", v.num("battery", "bmsTemp")),
    _volts("bms_charge_voltage", "BMS Charge Voltage", v.num("battery", "chargeVolt"), **_LIMIT),
    _volts("bms_discharge_voltage", "BMS Discharge Voltage", v.nonzero(v.num("battery", "dischargeVolt")), **_LIMIT),
    _amps("bms_charge_limit", "BMS Charge Current Limit", v.num("battery", "chargeCurrentLimit"), **_LIMIT),
    _amps("bms_discharge_limit", "BMS Discharge Current Limit", v.num("battery", "dischargeCurrentLimit"), **_LIMIT),
    _volts("battery2_voltage", "Battery 2 Voltage", v.with_second_battery(v.num("battery", "batteryVolt2"))),
    _amps("battery2_current", "Battery 2 Current", v.with_second_battery(v.num("battery", "batteryCurrent2"))),
    _power("battery2_power", "Battery 2 Power", v.with_second_battery(v.num("battery", "batteryPower2"))),
    _temp("battery2_temperature", "Battery 2 Temperature", v.with_second_battery(v.num("battery", "batteryTemp2"))),
    _soc("battery2_soc", "Battery 2 SOC", v.with_second_battery(v.num("battery", "batterySoc2"))),
    # Inverter health
    _temp("dc_temperature", "DC Temperature", v.temperature("dc", 0)),
    _temp("igbt_temperature", "AC Temperature", v.temperature("igbt", 1)),
    _sensor("run_status", "Run Status", v.text("details", "runStatus")),
    _sensor("last_report", "Last Cloud Report", v.moment("inverter", "updateAt"),
            device_class=DC.TIMESTAMP, **_SETTING),
    _sensor("main_firmware", "Main Firmware", v.text("inverter", "version", "masterVer"), **_SETTING),
    _sensor("comm_firmware", "Communication Firmware", v.text("inverter", "version", "hmiVer"), **_SETTING),
    _sensor("event_warnings", "Warnings", v.num("events", "warning"), suggested_display_precision=0, **_SETTING),
    _sensor("event_faults", "Faults", v.num("events", "fault"), suggested_display_precision=0, **_SETTING),
    # Settings, read-only
    *_schedule(),
    _power("peak_shaving_power", "Grid Peak Shaving Power", v.num("settings", "gridPeakPower"), **_LIMIT),
    _amps("max_charge_current", "Battery Max Charge Current", v.num("settings", "batteryMaxCurrentCharge"), **_LIMIT),
    _amps("max_discharge_current", "Battery Max Discharge Current", v.num("settings", "batteryMaxCurrentDischarge"), **_LIMIT),
    _amps("grid_charge_current", "Grid Charge Current Limit", v.num("settings", "sdBatteryCurrent"), **_LIMIT),
    _amps("generator_charge_current", "Generator Charge Current Limit",
          v.num("settings", "generatorBatteryCurrent"), **_LIMIT),
    _power("max_sell_power", "Max Sell Power", v.num("settings", "solarMaxSellPower"), **_LIMIT),
    _volts("absorb_voltage", "Battery Absorb Voltage", v.num("settings", "absorptionVolt"), **_LIMIT),
    _volts("float_voltage", "Battery Float Voltage", v.num("settings", "floatVolt"), **_LIMIT),
    _volts("equalize_voltage", "Battery Equalize Voltage", v.num("settings", "equVoltCharge"), **_LIMIT),
    _sensor("grid_charge_start_soc", "Grid Charge Start Level", v.num("settings", "sdStartCap"),
            native_unit_of_measurement=PERCENTAGE, suggested_display_precision=0, **_SETTING),
    _sensor("generator_start_soc", "Generator Start Level", v.num("settings", "generatorStartCap"),
            native_unit_of_measurement=PERCENTAGE, suggested_display_precision=0, **_SETTING),
    _sensor("battery_shutdown_soc", "Battery Shutdown Level", v.num("settings", "batteryShutdownCap"),
            native_unit_of_measurement=PERCENTAGE, suggested_display_precision=0, **_SETTING),
    _sensor("battery_low_soc", "Battery Low Level", v.num("settings", "batteryLowCap"),
            native_unit_of_measurement=PERCENTAGE, suggested_display_precision=0, **_SETTING),
    _sensor("battery_restart_soc", "Battery Restart Level", v.num("settings", "batteryRestartCap"),
            native_unit_of_measurement=PERCENTAGE, suggested_display_precision=0, **_SETTING),
    _sensor("battery_capacity", "Battery Capacity", v.num("settings", "batteryCap"),
            native_unit_of_measurement="Ah", suggested_display_precision=0, **_SETTING),
)


class SolArkSensor(SolArkEntity, SensorEntity):
    """A Sol-Ark sensor."""

    entity_description: SolArkSensorDescription

    @property
    def native_value(self) -> Any:
        """Return the reading."""
        return self._value


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SolArkConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the sensors."""
    add_when_reported(
        entry,
        async_add_entities,
        SENSORS,
        lambda coordinator, d: SolArkSensor(coordinator, d, d.value),
    )
