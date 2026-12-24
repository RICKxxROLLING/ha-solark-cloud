"""Tests for the Sol-Ark integration."""

import json
from datetime import timedelta

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er

from custom_components.solark.binary_sensor import BINARY_SENSORS
from custom_components.solark.diagnostics import async_get_config_entry_diagnostics
from custom_components.solark.sensor import SENSORS

from .conftest import API, ENTRY_ID, PLANT, SN

# What version 5.0.2 registered: key -> entity id, unit, state class.
ORIGINAL = {
    "pv_power": ("sensor.solark_pv_power", "W", "measurement"),
    "battery_power": ("sensor.solark_battery_power", "W", "measurement"),
    "grid_power": ("sensor.solark_grid_power_net", "W", "measurement"),
    "load_power": ("sensor.solark_load_power", "W", "measurement"),
    "grid_import_power": ("sensor.solark_grid_import_power", "W", "measurement"),
    "grid_export_power": ("sensor.solark_grid_export_power", "W", "measurement"),
    "battery_soc": ("sensor.solark_battery_soc", "%", "measurement"),
    "energy_today": ("sensor.solark_energy_today", "kWh", "total_increasing"),
    "energy_total": ("sensor.solark_energy_total", "kWh", "total_increasing"),
}


async def setup(hass, entry):
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def state(hass, entity_id):
    found = hass.states.get(entity_id)
    return found.state if found else None


async def poll(hass, entry, seconds):
    """Poll as if this much time had passed since the last poll."""
    for feed in entry.runtime_data.feeds.values():
        if feed.tried is not None:
            feed.tried -= seconds
        if feed.answered is not None:
            feed.answered -= seconds
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


async def test_original_entities_keep_ids(hass, cloud, entry):
    """An upgrade keeps each entity, renamed ones included."""
    registry = er.async_get(hass)
    for key, (entity_id, _, _) in ORIGINAL.items():
        registry.async_get_or_create(
            "sensor", "solark", f"{ENTRY_ID}_{key}", config_entry=entry,
            suggested_object_id=entity_id.split(".")[1],
        )
    registry.async_update_entity("sensor.solark_energy_today", new_entity_id="sensor.renamed")
    await setup(hass, entry)
    for key, (entity_id, unit, state_class) in ORIGINAL.items():
        entity_id = "sensor.renamed" if key == "energy_today" else entity_id
        assert registry.async_get_entity_id("sensor", "solark", f"{ENTRY_ID}_{key}") == entity_id
        attributes = hass.states.get(entity_id).attributes
        assert attributes["unit_of_measurement"] == unit
        assert attributes["state_class"] == state_class


async def test_fresh_install_uses_same_ids(hass, cloud, entry):
    await setup(hass, entry)
    for entity_id, _, _ in ORIGINAL.values():
        assert state(hass, entity_id) not in (None, "unavailable", "unknown")


async def test_values(hass, cloud, entry):
    await setup(hass, entry)
    expected = {
        "sensor.solark_pv_power": "8000.0",
        "sensor.solark_battery_power": "-6500.0",
        "sensor.solark_energy_total": "5000.5",
        "sensor.solark_grid_voltage_l1": "122.1",
        "sensor.solark_grid_frequency": "60.01",
        "sensor.solark_grid_bought_today": "3.9",
        "sensor.solark_battery_voltage": "52.9",
        "sensor.solark_battery_status": "charging",
        "sensor.solark_pv1_voltage": "380.2",
        "sensor.solark_dc_temperature": "51.5",
        "sensor.solark_ac_temperature": "44.0",
        "sensor.solark_slot_1_start": "01:00",
        "sensor.solark_last_cloud_report": "2026-01-01T15:10:00+00:00",
        "binary_sensor.solark_grid_power_present": "on",
        "binary_sensor.solark_grid_relay": "on",
        "binary_sensor.solark_slot_1_grid_charge": "off",
        "binary_sensor.solark_slot_2_grid_charge": "on",
    }
    assert {e: state(hass, e) for e in expected} == expected
    # Not reported, or not installed.
    for missing in ("sensor.solark_pv2_voltage", "sensor.solark_battery_2_soc",
                    "sensor.solark_generator_frequency"):
        assert hass.states.get(missing) is None


async def test_readings_the_inverter_does_not_supply(hass, cloud, entry):
    """Placeholders are not shown, and the cloud's wrong UPS total is not used."""
    cloud.answers["temperatures"]["infos"][0]["records"][-1]["value"] = "-50.5"
    cloud.apply()
    await setup(hass, entry)
    for missing in ("dc_temperature", "load_current_l1", "bms_discharge_voltage"):
        assert hass.states.get(f"sensor.solark_{missing}") is None
    assert state(hass, "sensor.solark_ups_power") == "1000.0"
    assert state(hass, "sensor.solark_bms_current") == "-120.0"
    assert state(hass, "sensor.solark_grid_export_power") == "0.0"


async def test_every_sensor_has_a_unique_key_and_name():
    for descriptions in (SENSORS, BINARY_SENSORS):
        assert len({d.key for d in descriptions}) == len(descriptions)
        assert len({d.name for d in descriptions}) == len(descriptions)


async def test_grid_goes_down_and_comes_back(hass, cloud, entry):
    await setup(hass, entry)
    for volts, expected in (("0.3", "off"), ("95.0", "on")):
        for phase in cloud.answers["grid"]["vip"]:
            phase["volt"] = volts
        cloud.apply()
        await poll(hass, entry, 30)
        assert state(hass, "binary_sensor.solark_grid_power_present") == expected


async def test_flow_failure_holds_then_goes_unavailable(hass, cloud, entry):
    """A failure never shows as zero."""
    await setup(hass, entry)
    flow = cloud.answers.pop("flow")
    cloud.apply()
    await poll(hass, entry, 60)
    assert state(hass, "sensor.solark_pv_power") == "8000.0"
    await poll(hass, entry, 600)
    assert state(hass, "sensor.solark_pv_power") == "unavailable"
    cloud.answers["flow"] = flow
    cloud.apply()
    await poll(hass, entry, 30)
    assert state(hass, "sensor.solark_pv_power") == "8000.0"


async def test_other_feeds_can_fail_alone(hass, cloud, entry):
    """Only the flow is needed; sensors appear when their feed first answers."""
    held = {k: cloud.answers.pop(k) for k in list(cloud.answers) if k not in ("flow", "inverters")}
    cloud.apply()
    await setup(hass, entry)
    assert state(hass, "sensor.solark_pv_power") == "8000.0"
    assert state(hass, "sensor.solark_energy_total") == "unavailable"
    assert hass.states.get("sensor.solark_grid_voltage_l1") is None
    cloud.answers.update(held)
    cloud.apply()
    await poll(hass, entry, 900)
    assert state(hass, "sensor.solark_grid_voltage_l1") == "122.1"
    assert state(hass, "sensor.solark_energy_total") == "5000.5"


async def test_inverter_list_failure_is_retried(hass, cloud, entry):
    held = cloud.answers.pop("inverters")
    cloud.apply()
    await setup(hass, entry)
    assert state(hass, "sensor.solark_pv_power") == "8000.0"
    cloud.answers["inverters"] = held
    cloud.apply()
    await poll(hass, entry, 30)
    assert state(hass, "sensor.solark_grid_voltage_l1") == "122.1"


async def test_zero_lifetime_total_is_ignored(hass, cloud, entry):
    await setup(hass, entry)
    cloud.answers["plant"]["etotal"] = 0
    cloud.apply()
    await poll(hass, entry, 30)
    assert state(hass, "sensor.solark_energy_total") == "unavailable"


async def test_cloud_down_at_start_is_retried(hass, cloud, entry):
    cloud.answers.clear()
    cloud.apply()
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_polling_pace(hass, cloud, entry):
    """Slow feeds are not read on every poll."""
    await setup(hass, entry)
    cloud.mock.mock_calls.clear()
    await poll(hass, entry, 30)
    paths = sorted(call[1].path.rsplit("/", 2)[-2:] for call in cloud.mock.mock_calls)
    assert len(paths) == 3, paths


async def test_refused_token_signs_in_again_once(hass, cloud, entry):
    await setup(hass, entry)
    cloud.mock.clear_requests()
    cloud.mock.post(f"{API}/oauth/token",
                    json={"code": 0, "data": {"access_token": "tok2", "expires_in": 3600}})
    cloud.mock.get(f"{API}/x", status=401)
    with pytest.raises(Exception, match="401"):
        await entry.runtime_data.client.get("/x")
    methods = [call[0].upper() for call in cloud.mock.mock_calls]
    assert methods == ["GET", "POST", "GET"]


async def test_diagnostics_hide_private_data(hass, cloud, entry):
    await setup(hass, entry)
    text = json.dumps(await async_get_config_entry_diagnostics(hass, entry))
    for secret in ("secret-pw", "example.test", SN, PLANT, "tok\""):
        assert secret not in text
    assert "122.1" in text


async def test_unload(hass, cloud, entry):
    await setup(hass, entry)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_config_flow(hass, cloud):
    result = await hass.config_entries.flow.async_init("solark", context={"source": "user"})
    data = {"username": "b@example.test", "password": "pw", "plant_id": PLANT,
            "auto_discover_api": False, "base_url": "https://www.example.test",
            "api_url": API, "scan_interval": 30}
    cloud.mock.clear_requests()
    cloud.mock.post(f"{API}/oauth/token", json={"code": 102, "msg": "bad"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], data)
    assert result["errors"] == {"base": "auth_failed"}
    cloud.apply()
    result = await hass.config_entries.flow.async_configure(result["flow_id"], data)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == f"SolArk {PLANT}"


async def test_options_flow(hass, cloud, entry):
    await setup(hass, entry)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"auto_discover_api": False, "base_url": "https://www.example.test",
         "api_url": API, "scan_interval": 60},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.runtime_data.update_interval == timedelta(seconds=60)


async def test_api_address_lookup(hass, aioclient_mock):
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    from custom_components.solark.api import discover_api_url

    aioclient_mock.get("https://p.test/", text='<script src=/static/js/app.df34cf31.js></script>')
    aioclient_mock.get("https://p.test/static/js/app.df34cf31.js",
                       text='a:1,VUE_APP_BASE_API:"https://api.p.test",VUE_APP_SSE_API:"https://z"')
    session = async_get_clientsession(hass)
    assert await discover_api_url(session, "https://p.test") == "https://api.p.test"
