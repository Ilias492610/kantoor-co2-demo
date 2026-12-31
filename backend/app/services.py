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
