import secrets
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from app.main import Settings, create_app
from fastapi.testclient import TestClient

from app import db
from app.accounts import password_hash
from app.security import token_hash


class HttpTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "api.sqlite"
        self.user_id = str(uuid4())
        self.admin_id = str(uuid4())
        self.device_id = str(uuid4())
        self.device_key = secrets.token_hex(32)
        self.password = secrets.token_urlsafe(24)
        self.settings = Settings(path=self.path, origin="https://testserver")
        self.client = TestClient(create_app(self.settings), base_url=self.settings.origin)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        with closing(db.connect(self.path)) as conn:
            for user_id, email, role in (
                (self.user_id, "owner@example.test", "USER"),
                (self.admin_id, "admin@example.test", "ADMIN"),
            ):
                conn.execute(
                    "INSERT INTO users VALUES (?, ?, ?, ?, 1)",
                    (user_id, email, password_hash(self.password), role),
                )
            conn.execute(
                "INSERT INTO devices VALUES (?, ?, ?, ?, 1)",
                (self.device_id, self.user_id, "Werkplek", token_hash(self.device_key)),
            )
            conn.execute(
                "INSERT INTO configurations VALUES (?, 1, 1000, ?)",
                (self.device_id, "2026-11-29T10:00:00.000Z"),
            )

    @property
    def device_headers(self):
        return {"Authorization": "ApiKey " + self.device_key}

    def csrf(self):
        return {"Origin": self.settings.origin, "X-CSRF-Token": self.client.cookies["csrf_token"]}

    def login(self, email="owner@example.test"):
        initial = self.client.get("/login")
        self.assertEqual(initial.status_code, 200)
        cookie_headers = initial.headers.get_list("set-cookie")
        self.assertTrue(any("HttpOnly" in line and "Secure" in line for line in cookie_headers if line.startswith("sid=")))
        sid = self.client.cookies["sid"]
        response = self.client.post("/api/v1/auth/login", json={"email": email, "password": self.password}, headers=self.csrf())
        self.assertEqual(response.status_code, 200, response.text)
        self.assertNotEqual(sid, self.client.cookies["sid"])
        return response

    def test_device_key_and_measurement_contract(self):
        target = "/api/v1/device/config"
        denied = self.client.get(target)
        self.assertEqual(denied.status_code, 401)
        self.assertEqual(denied.json()["error"]["code"], "INVALID_DEVICE_KEY")
        self.assertEqual(denied.headers["X-Request-ID"], denied.json()["error"]["request_id"])
        granted = self.client.get(target, headers=self.device_headers)
        self.assertEqual(granted.status_code, 200)
        self.assertEqual(granted.json(), {
            "device_id": self.device_id, "config_version": 1, "enabled": True,
            "sample_interval_seconds": 10, "rights_ttl_seconds": 600,
        })
        self.assertEqual(granted.headers["Cache-Control"], "no-store")
        payload = {
            "boot_id": str(uuid4()), "sequence": 0, "measured_at": None, "sensor_status": "ok",
            "temp_c": 21.5, "co2_ppm": 1080, "sensor_error": None, "simulated": False,
        }
        measurements = "/api/v1/device/measurements"
        invalid = self.client.post(measurements, json=dict(payload, device_id=self.device_id), headers=self.device_headers)
        self.assertEqual(invalid.status_code, 422)
        simulated = self.client.post(measurements, json=dict(payload, simulated=True), headers=self.device_headers)
        self.assertEqual(simulated.status_code, 403)
        self.assertEqual(self.client.post(measurements, json=payload, headers=self.device_headers).status_code, 201)
        self.assertEqual(self.client.post(measurements, json=payload, headers=self.device_headers).status_code, 200)
        self.assertEqual(self.client.post(measurements, json=dict(payload, co2_ppm=1081), headers=self.device_headers).status_code, 409)
        oversized = self.client.post(measurements, content="x" * 2049, headers=self.device_headers)
        self.assertEqual(oversized.status_code, 413)
        self.login()
        device = self.client.get("/api/v1/devices").json()["items"][0]
        self.assertIs(device["warning"], True)
        self.assertEqual(device["last_measurement"]["co2_ppm"], 1080)
        self.assertNotIn("system", device)

    def test_user_config_conflict_and_admin_restriction(self):
        response = self.client.get("/api/v1/devices")
        self.assertEqual(response.status_code, 401)
        self.login()
        own = f"/api/v1/devices/{self.device_id}/config"
        change = {"version": 1, "co2_limit_ppm": 1200}
        self.assertEqual(self.client.patch(own, json=change).status_code, 403)
        edited = self.client.patch(own, json=change, headers=self.csrf())
        self.assertEqual(edited.json(), {"config_version": 2, "co2_limit_ppm": 1200})
        self.assertEqual(self.client.patch(own, json=change, headers=self.csrf()).status_code, 409)
        other = f"/api/v1/devices/{uuid4()}/measurements"
        self.assertEqual(self.client.get(other).status_code, 404)
        admin_path = f"/api/v1/admin/devices/{self.device_id}"
        self.assertEqual(self.client.patch(admin_path, json={"enabled": False}, headers=self.csrf()).status_code, 403)
        self.assertEqual(self.client.get("/admin/devices").status_code, 403)
        self.assertEqual(self.client.post("/api/v1/auth/logout", json={}, headers=self.csrf()).status_code, 204)
        self.assertEqual(self.client.get("/api/v1/devices").status_code, 401)

    def test_admin_can_list_users_and_disable_device(self):
        self.login("admin@example.test")
        self.assertEqual(len(self.client.get("/api/v1/admin/users").json()["items"]), 2)
        target = f"/api/v1/admin/devices/{self.device_id}"
        status = self.client.patch(target, json={"enabled": False}, headers=self.csrf())
        self.assertEqual(status.status_code, 200)
        self.assertIs(status.json()["enabled"], False)
        self.assertIn("system", status.json())
        rights = self.client.get("/api/v1/device/config", headers=self.device_headers).json()
        self.assertIs(rights["enabled"], False)
        self.assertEqual(rights["config_version"], 2)
        data = {"boot_id": str(uuid4()), "sequence": 0, "measured_at": None, "sensor_status": "ok",
                "temp_c": 21.5, "co2_ppm": 1080, "sensor_error": None, "simulated": False}
        response = self.client.post("/api/v1/device/measurements", json=data, headers=self.device_headers)
        self.assertEqual(response.json()["error"]["code"], "DEVICE_DISABLED")
