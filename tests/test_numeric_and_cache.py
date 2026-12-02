import threading

import pytest

from tion.tion import TionApi, to_float


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (1, 1.0),
        (1.5, 1.5),
        ("2.5", 2.5),
        ("unknown", None),
        ("NaN", None),
        ("nan", None),
        ("", None),
        (None, None),
        (True, None),
        (False, None),
    ],
)
def test_to_float(value, expected):
    assert to_float(value) == expected


def _api(interval: int = 60) -> TionApi:
    api = object.__new__(TionApi)
    api._min_update_interval = interval
    api._last_update = 0
    api._last_attempt = 0
    api._data = [object()]
    api._presets_cache = {}
    api._lock = threading.Lock()
    return api


def test_get_data_keeps_previous_data_on_failure(monkeypatch):
    api = _api()
    calls = []

    def fake_get(url):
        calls.append(url)
        return None

    monkeypatch.setattr(api, "_get_url_response", fake_get)

    assert api.get_data(force=True) is False
    assert api._data, "previous data must not be cleared on a failed refresh"
    assert len(calls) == 1


def test_get_data_throttles_failed_attempts(monkeypatch):
    api = _api()
    calls = []

    def fake_get(url):
        calls.append(url)
        return None

    monkeypatch.setattr(api, "_get_url_response", fake_get)

    assert api.get_data(force=True) is False
    assert api.get_data() is True, "throttled call must not hit the network"
    assert len(calls) == 1


def test_presets_are_cached(monkeypatch):
    api = _api()
    calls = []

    def fake_get(url):
        calls.append(url)
        if "/preset/" in url:
            return [{"guid": "p1", "climate_settings": {}, "devices": []}]
        return [{"zones": [{"guid": "z1", "is_virtual": False}]}]

    monkeypatch.setattr(api, "_get_url_response", fake_get)

    assert api.get_data(force=True) is True
    assert len(calls) == 2, "location + presets"

    api._last_attempt = 0  # bypass the update throttle
    assert api.get_data() is True
    assert len(calls) == 3, "presets must be served from cache"
    assert sum("/preset/" in url for url in calls) == 1

    assert api.get_data(force=True) is True
    assert len(calls) == 4, "forced data refresh must still use the preset cache"
    assert sum("/preset/" in url for url in calls) == 1

    assert api.get_data(force=True, force_presets=True) is True
    assert sum("/preset/" in url for url in calls) == 2


def test_forced_preset_load_forces_presets_refresh():
    api = _api()
    calls = []

    def fake_get_data(**kwargs):
        calls.append(kwargs)
        return False

    api.get_data = fake_get_data

    api._get_zone_presets_data(guid="z1")
    api._get_zone_presets_data(guid="z1", force=True)

    assert calls == [
        {"force": False, "force_presets": False},
        {"force": True, "force_presets": True},
    ]


def _preset(api, zone_guid: str = "z1"):
    from tion.tion import ZonePreset

    preset = object.__new__(ZonePreset)
    preset._api = api
    preset._zone = type("Zone", (), {"guid": zone_guid})()
    preset._guid = "p1"
    preset._device_id = "d1"
    preset._device = type("Device", (), {"type": "breezer3"})()
    preset._devices = [object()]
    preset.name = "Night"
    preset._icon = 0
    preset.mode = "auto"
    preset.co2 = 800
    preset.speed = 1
    preset.speed_max_set = 2
    preset.speed_min_set = 0
    preset.t_set = 15
    preset.is_on = False
    preset.gate = "inside"
    preset.heater_enabled = False
    return preset


def test_send_updates_presets_cache(monkeypatch):
    api = _api()
    api.authorization = "Bearer test"
    other_preset = {
        "guid": "p2",
        "name": "Day",
        "devices": [{"id": "d1", "speed_max_set": 5}],
    }
    api._presets_cache["z1"] = (0, [
        {
            "guid": "p1",
            "name": "Night",
            "icon": 0,
            "climate_settings": {"mode": "auto", "co2": 800},
            "devices": [{
                "id": "d1",
                "speed": 0,
                "speed_max_set": 0,
                "speed_min_set": 0,
                "t_set": 15,
                "is_on": False,
                "gate": 0,
                "heater_mode": "maintenance",
            }],
        },
        other_preset,
    ])

    class Response:
        status_code = 200

        def json(self):
            return {}

    monkeypatch.setattr("tion.tion.requests.put", lambda *args, **kwargs: Response())

    assert _preset(api).send() is True
    timestamp, presets = api._presets_cache["z1"]
    assert timestamp > 0
    assert presets[0]["devices"][0]["speed_max_set"] == 2
    assert presets[1] == other_preset

    second_preset = _preset(api)
    second_preset._guid = "p2"
    second_preset.speed_max_set = 1
    assert second_preset.send() is True

    _, presets = api._presets_cache["z1"]
    assert presets[0]["devices"][0]["speed_max_set"] == 2
    assert presets[1]["devices"][0]["speed_max_set"] == 1


def test_get_data_does_not_block_when_refresh_in_progress(monkeypatch):
    api = _api()
    calls = []

    def fake_get(url):
        calls.append(url)
        return None

    monkeypatch.setattr(api, "_get_url_response", fake_get)

    api._lock.acquire()
    try:
        assert api.get_data() is True, "must return current data immediately"
        assert calls == [], "must not start a second concurrent refresh"
    finally:
        api._lock.release()


def test_breezer_normalizes_unknown_values():
    from tion.tion import Breezer, TionZones, TionZonesDevices

    device = TionZonesDevices(
        {
            "guid": "breezer-guid",
            "name": "Breezer",
            "type": "breezer4",
            "firmware": "1",
            "hardware": "1",
            "t_min": "unknown",
            "t_max": "30",
            "data": {
                "data_valid": True,
                "is_on": True,
                "speed": "unknown",
                "t_in": "unknown",
                "t_out": "NaN",
                "t_set": "unknown",
                "speed_min_set": "",
                "speed_max_set": "6",
                "speed_limit": "6",
                "heater_enabled": True,
            },
        }
    )
    zone = TionZones({"guid": "zone-guid", "name": "Room"})

    breezer = Breezer(device, zone, _api())

    assert breezer.valid
    assert breezer.t_in is None
    assert breezer.t_out is None
    assert breezer.speed == 0
    assert breezer.t_set is None
    assert breezer.speed_min_set is None
    assert breezer.speed_max_set == 6.0
    assert breezer.t_min is None
    assert breezer.t_max == 30.0


def test_magicair_normalizes_unknown_values():
    from tion.tion import MagicAir, TionZones, TionZonesDevices

    device = TionZonesDevices(
        {
            "guid": "magicair-guid",
            "name": "MagicAir",
            "type": "co2mb",
            "data": {"co2": "unknown", "temperature": "NaN", "humidity": ""},
        }
    )
    zone = TionZones({"guid": "zone-guid", "name": "Room"})

    magicair = MagicAir(device, zone, _api())

    assert magicair.valid
    assert magicair.co2 is None
    assert magicair.temperature is None
    assert magicair.humidity is None
