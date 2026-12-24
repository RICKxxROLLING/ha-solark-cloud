"""Fixtures: a pretend cloud with made-up numbers."""

import copy
import re

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

API = "https://api.example.test"
ENTRY_ID = "entry1"
SN = "1234567890"
PLANT = "424242"


@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations):
    """Load the integration under test."""


ANSWERS = {
    "flow": {
        "pvPower": 8000, "battPower": 6500, "gridOrMeterPower": 0,
        "loadOrEpsPower": 1500, "genPower": 0, "minPower": 0, "soc": 42.0,
        "dataRefreshInfo": {"plantId": int(PLANT)}, "toBat": True, "batTo": False, "gridTo": False, "toGrid": False,
        "bmsCommFaultFlag": False,
    },
    "plant": {"etoday": 12.6, "etotal": 5000.5, "pac": 8000},
    "inverters": {"infos": [{
        "sn": SN, "status": 1, "etoday": 1.0, "etotal": 2.0,
        "updateAt": "2026-01-01T15:10:00Z",
        "version": {"masterVer": "7.0", "softVer": "1.0", "hmiVer": "1.4"},
    }]},
    "grid": {
        "vip": [{"volt": "122.1", "current": "0.1", "power": 5},
                {"volt": "121.4", "current": "0.2", "power": 6}],
        "fac": "60.01", "pac": 11, "acRealyStatus": 1, "status": 1,
        "etodayFrom": "3.9", "etotalFrom": "700.1", "limiterPowerArr": [5, 6],
    },
    "battery": {"voltage": "52.9", "current": "-120.5", "temp": "31.0",
                "status": 1, "bmsCurrent": 120, "dischargeVolt": 0, "etodayChg": "9.1", "batteryVolt2": "0.0", "batterySoc2": "0.0"},
    "load": {"vip": [{"volt": "120.0", "current": "0.0", "power": 700}],
             "loadFac": 60.0, "dailyUsed": 8.2, "upsPowerL1": 700, "upsPowerL2": 300,
             "upsPowerL3": 0, "upsPowerTotal": 100},
    "input": {"pvIV": [{"pvNo": 1, "vpv": "380.2", "ipv": "10.1", "ppv": "3840"}]},
    "output": {"vip": [{"volt": "120.1", "current": "5", "power": 700}], "fac": 60.0},
    "settings": {"sellTime1": "01:00", "cap1": "25", "sellTime1Pac": "9000",
                 "time1on": "false", "time2on": "true", "gridPeakShaving": "1",
                 "gridPeakPower": "4000"},
    "temperatures": {"infos": [
        {"label": "DC Temp", "records": [{"time": "a", "value": "50.0"}, {"time": "b", "value": "51.5"}]},
        {"label": "IGBT Temp", "records": [{"time": "b", "value": "44.0"}]},
    ]},
    "details": {"sn": SN, "plant": {"id": PLANT, "email": "a@example.test"}},
    "events": {"warning": 0, "fault": 0},
}

PATHS = {
    "flow": f"/api/v1/plant/energy/{PLANT}/flow",
    "plant": f"/api/v1/plant/{PLANT}/realtime",
    "inverters": f"/api/v1/plant/{PLANT}/inverters",
    "events": f"/api/v1/plant/{PLANT}/eventCount",
    "grid": f"/api/v1/inverter/grid/{SN}/realtime",
    "battery": f"/api/v1/inverter/battery/{SN}/realtime",
    "load": f"/api/v1/inverter/load/{SN}/realtime",
    "input": f"/api/v1/inverter/{SN}/realtime/input",
    "output": f"/api/v1/inverter/{SN}/realtime/output",
    "generator": f"/api/v1/inverter/gen/{SN}/realtime",
    "settings": f"/api/v1/dy/store/{SN}/read",
    "temperatures": f"/api/v1/inverter/{SN}/output/day",
    "details": f"/api/v1/inverter/{SN}",
}


class Cloud:
    """Answers requests from a dict that tests can change."""

    def __init__(self, mock):
        self.mock = mock
        self.answers = copy.deepcopy(ANSWERS)
        self.apply()

    def apply(self):
        self.mock.clear_requests()
        self.mock.post(f"{API}/oauth/token",
                       json={"code": 0, "data": {"access_token": "tok", "expires_in": 3600}})
        for name, path in PATHS.items():
            url = re.compile(re.escape(API + path) + r"(\?.*)?$")
            if name in self.answers:
                self.mock.get(url, json={"code": 0, "data": self.answers[name]})
            else:
                self.mock.get(url, status=504)


@pytest.fixture
def cloud(aioclient_mock):
    return Cloud(aioclient_mock)


@pytest.fixture
def entry(hass):
    entry = MockConfigEntry(
        domain="solark", entry_id=ENTRY_ID, title=f"SolArk {PLANT}",
        data={"username": "a@example.test", "password": "secret-pw", "plant_id": PLANT,
              "base_url": "https://www.example.test", "api_url": API,
              "auto_discover_api": False, "scan_interval": 30},
    )
    entry.add_to_hass(hass)
    return entry
