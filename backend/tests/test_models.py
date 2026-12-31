import unittest
from uuid import uuid4

from pydantic import ValidationError

from app.models import DeviceAdminUpdate, DeviceConfigUpdate, Measurement


class ModelTests(unittest.TestCase):
    def measurement(self, **changes):
        return {
            "boot_id": str(uuid4()), "sequence": 0, "measured_at": None, "sensor_status": "ok",
            "temp_c": 20, "co2_ppm": 1000, "sensor_error": None, "simulated": False,
        } | changes

    def test_normalizes_utc_timestamps(self):
        item = Measurement(**self.measurement(measured_at="2026-11-29T10:00:00+00:00"))
        self.assertEqual(item.measured_at, "2026-11-29T10:00:00.000Z")

    def test_rejects_invalid_values_and_bool_coercion(self):
        for field in ({"co2_ppm": "1000"}, {"sequence": True}, {"simulated": 1},
                      {"co2_ppm": 40001}, {"temp_c": float("nan")},
                      {"measured_at": "2026-11-29T10:00:00+01:00"},
                      {"sensor_status": "error", "sensor_error": "READ_FAILED"}):
            with self.subTest(field=field), self.assertRaises(ValidationError):
                Measurement(**self.measurement(**field))

    def test_validates_limit_and_admin_changes(self):
        with self.assertRaises(ValidationError):
            DeviceConfigUpdate(version=1, co2_limit_ppm=2001)
        for fields in ({}, {"enabled": None}, {"name": "   "}, {"enabled": 0}):
            with self.subTest(fields=fields), self.assertRaises(ValidationError):
                DeviceAdminUpdate(**fields)
        self.assertEqual(DeviceAdminUpdate(name="  Lokaal  ").name, "Lokaal")
        self.assertFalse(DeviceAdminUpdate(enabled=False).enabled)


def test_https_origin_matches_browser_serialization(monkeypatch):
    from app.settings import Settings

    monkeypatch.setenv("APP_ORIGIN", "https://LOCALHOST:443")
    monkeypatch.setenv("SIMULATION_ENABLED", "false")
    assert Settings.from_env().origin == "https://localhost"

    monkeypatch.setenv("APP_ORIGIN", "https://[::1]:8443")
    assert Settings.from_env().origin == "https://[::1]:8443"
