import json
import logging
from datetime import datetime, timedelta

from . import db

log = logging.getLogger("kantoorco2")
_MEASUREMENT_FIELDS = ("measured_at", "temp_c", "co2_ppm", "simulated")
_DEVICE_QUERY = """
    SELECT d.id, d.name, d.owner_id, d.enabled, c.version AS config_version, c.co2_limit_ppm
    FROM devices d JOIN configurations c ON c.device_id = d.id
"""


def audit(conn, actor, event_type, now, request_id, *, device_id=None, details=None):
    record = {
        "at": db.utc_text(now), "actor": actor, "event_type": event_type,
        "device_id": device_id, "request_id": request_id, "details": details or {},
    }
    conn.execute(
        "INSERT INTO audit_events(actor, device_id, event_type, at, request_id, details) VALUES (?, ?, ?, ?, ?, ?)",
        (actor, device_id, event_type, record["at"], request_id, json.dumps(record["details"])),
    )
    log.info("%s", json.dumps(record))


def save_measurement(conn, device_id, payload, now, request_id):
    with db.write(conn):
        enabled = conn.execute("SELECT enabled FROM devices WHERE id = ?", (device_id,)).fetchone()
        if not enabled or not enabled["enabled"]:
            return 403, {}

        if payload["sensor_status"] == "error":
            audit(conn, device_id, "sensor_error", now, request_id, device_id=device_id,
                  details={"sensor_error": payload["sensor_error"]})
            return 202, {"accepted": True, "measurement_id": None, "event": "sensor_error", "request_id": request_id}

        previous = conn.execute(
            "SELECT id, measured_at, temp_c, co2_ppm, simulated FROM measurements "
            "WHERE device_id = ? AND boot_id = ? AND sequence = ?",
            (device_id, payload["boot_id"], payload["sequence"]),
        ).fetchone()
        if previous:
            if any(previous[field] != payload[field] for field in _MEASUREMENT_FIELDS):
                return 409, {}
            return 200, {"accepted": True, "duplicate": True, "measurement_id": previous["id"], "request_id": request_id}

        row = conn.execute(
            "INSERT INTO measurements(device_id, boot_id, sequence, measured_at, received_at, temp_c, co2_ppm, simulated) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                device_id, payload["boot_id"], payload["sequence"], payload["measured_at"], db.utc_text(now),
                payload["temp_c"], payload["co2_ppm"], payload["simulated"],
            ),
        )
        audit(conn, device_id, "measurement_accepted", now, request_id, device_id=device_id,
              details={"simulated": payload["simulated"]})
        return 201, {"accepted": True, "duplicate": False, "measurement_id": row.lastrowid, "request_id": request_id}
