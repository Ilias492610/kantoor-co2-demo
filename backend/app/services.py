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


def owned_device(conn, user, device_id):
    if user["role"] == "ADMIN":
        return conn.execute(_DEVICE_QUERY + " WHERE d.id = ?", (device_id,)).fetchone()
    return conn.execute(_DEVICE_QUERY + " WHERE d.id = ? AND d.owner_id = ?", (device_id, user["id"])).fetchone()


def device_summary(conn, row, now: datetime, simulation_id, admin: bool):
    device = dict(row)
    device_id = device["id"]
    latest = conn.execute(
        "SELECT temp_c, co2_ppm, received_at, simulated FROM measurements WHERE device_id = ? ORDER BY id DESC LIMIT 1",
        (device_id,),
    ).fetchone()
    contact = conn.execute(
        "SELECT event_type, at, details FROM audit_events WHERE device_id = ? "
        "AND event_type IN ('sensor_error', 'measurement_accepted') ORDER BY id DESC LIMIT 1",
        (device_id,),
    ).fetchone()
    status = "unknown" if contact is None else ("error" if contact["event_type"] == "sensor_error" else "ok")
    reading = dict(latest, simulated=bool(latest["simulated"])) if latest else None
    fresh = bool(latest and latest["received_at"] > db.utc_text(now - timedelta(seconds=30)))
    if not device["enabled"]:
        warning = False
    elif status == "ok" and fresh:
        warning = latest["co2_ppm"] > device["co2_limit_ppm"]
    else:
        warning = None
    result = {
        **device, "enabled": bool(device["enabled"]), "last_sensor_status": status,
        "last_received_at": latest["received_at"] if latest else None, "warning": warning,
        "last_sensor_at": contact["at"] if contact else None,
        "simulated": device_id == simulation_id, "last_measurement": reading,
    }
    if admin:
        last_contact = conn.execute(
            "SELECT at FROM audit_events WHERE device_id = ? "
            "AND event_type IN ('device_contact','sensor_error','measurement_accepted') ORDER BY id DESC LIMIT 1",
            (device_id,),
        ).fetchone()
        count = conn.execute("SELECT COUNT(*) FROM measurements WHERE device_id = ?", (device_id,)).fetchone()[0]
        result["system"] = {
            "last_contact_at": last_contact["at"] if last_contact else None,
            "measurement_count": count,
            "last_sensor_error": json.loads(contact["details"]).get("sensor_error") if status == "error" else None,
        }
    return result


def visible_devices(conn, user, now, simulation_id):
    admin = user["role"] == "ADMIN"
    condition, params = ("", ()) if admin else (" WHERE d.owner_id = ?", (user["id"],))
    selected = conn.execute(_DEVICE_QUERY + condition + " ORDER BY d.name, d.id LIMIT 500", params)
    return [device_summary(conn, row, now, simulation_id, admin) for row in selected]


def measurement_history(conn, device_id, start, end, limit, before_id):
    sql = "SELECT id, boot_id, sequence, measured_at, received_at, temp_c, co2_ppm, simulated FROM measurements " \
          "WHERE device_id = ? AND received_at >= ? AND received_at <= ?"
    params = [device_id, db.utc_text(start), db.utc_text(end)]
    if before_id is not None:
        sql += " AND id < ?"
        params.append(before_id)
    params.append(limit + 1)
    rows = conn.execute(sql + " ORDER BY id DESC LIMIT ?", params).fetchall()
    items = [dict(row, simulated=bool(row["simulated"])) for row in rows[:limit]]
    return {"items": items, "next_before_id": items[-1]["id"] if len(rows) > limit else None}
