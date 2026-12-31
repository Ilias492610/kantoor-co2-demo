import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from app import db
from app.security import token_hash
from app.services import save_measurement, visible_devices


class DataTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "data.sqlite"
        db.migrate(self.path)
        db.migrate(self.path)
        self.conn = db.connect(self.path)
        self.addCleanup(self.conn.close)
        self.user_id = str(uuid4())
        self.device_id = str(uuid4())
        self.now = datetime(2026, 11, 29, 10, tzinfo=UTC)
        self.conn.execute(
            "INSERT INTO users VALUES (?, ?, ?, 'USER', 1)",
            (self.user_id, "user@example.test", "unused"),
        )
        self.conn.execute(
            "INSERT INTO devices VALUES (?, ?, ?, ?, 1)",
            (self.device_id, self.user_id, "Werkplek", token_hash("fake")),
        )
        self.conn.execute(
            "INSERT INTO configurations VALUES (?, 1, 1000, ?)",
            (self.device_id, db.utc_text(self.now)),
        )

    def test_foreign_keys_enabled(self):
        self.assertEqual(self.conn.execute("PRAGMA foreign_keys").fetchone()[0], 1)

    def test_idempotent_measurement_and_conflict(self):
        payload = {
            "boot_id": str(uuid4()), "sequence": 0, "measured_at": None,
            "temp_c": 23.1, "co2_ppm": 1100, "simulated": False,
            "sensor_status": "ok", "sensor_error": None,
        }
        key = str(uuid4())
        status, original = save_measurement(self.conn, self.device_id, payload, self.now, key)
        self.assertEqual(status, 201)
        status, duplicate = save_measurement(self.conn, self.device_id, payload, self.now, key)
        self.assertEqual(status, 200)
        self.assertEqual(duplicate["measurement_id"], original["measurement_id"])
        self.assertEqual(save_measurement(self.conn, self.device_id, dict(payload, co2_ppm=1101), self.now, key)[0], 409)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM measurements").fetchone()[0], 1)

    def test_warning_uses_fresh_current_measurement_and_ownership(self):
        payload = {
            "boot_id": str(uuid4()), "sequence": 0, "measured_at": None,
            "temp_c": 23.1, "co2_ppm": 1001, "simulated": False,
            "sensor_status": "ok", "sensor_error": None,
        }
        save_measurement(self.conn, self.device_id, payload, self.now, str(uuid4()))
        user = {"id": self.user_id, "role": "USER"}
        self.assertIs(visible_devices(self.conn, user, self.now, None)[0]["warning"], True)
        self.assertIsNone(visible_devices(self.conn, user, self.now + timedelta(seconds=30), None)[0]["warning"])
        self.assertEqual(visible_devices(self.conn, {"id": str(uuid4()), "role": "USER"}, self.now, None), [])
        error = dict(payload, sequence=1, temp_c=None, co2_ppm=None, sensor_status="error", sensor_error="READ_FAILED")
        later = self.now + timedelta(seconds=1)
        self.assertEqual(save_measurement(self.conn, self.device_id, error, later, str(uuid4()))[0], 202)
        result = visible_devices(self.conn, user, later, None)[0]
        self.assertEqual(result["last_sensor_status"], "error")
        self.assertIsNone(result["warning"])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM measurements").fetchone()[0], 1)
