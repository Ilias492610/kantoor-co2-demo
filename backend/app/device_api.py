import re
from hmac import compare_digest

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from . import services
from .http import Db, reject, utc_now
from .models import Measurement
from .security import token_hash

router = APIRouter(prefix="/api/v1/device")
_DEVICE_KEY = re.compile(r"ApiKey ([0-9a-fA-F]{64})", re.IGNORECASE)


def require_device(request, conn):
    header = request.headers.get("authorization", "")
    matched = _DEVICE_KEY.fullmatch(header)
    if not matched:
        reject(401, "INVALID_DEVICE_KEY")
    fingerprint = token_hash(matched.group(1).lower())
    device = conn.execute(
        "SELECT d.*, c.version FROM devices d JOIN configurations c ON c.device_id = d.id WHERE d.key_hash = ?",
        (fingerprint,),
    ).fetchone()
    if not compare_digest(fingerprint, device["key_hash"] if device else "0" * 64) or not device:
        reject(401, "INVALID_DEVICE_KEY")
    request.state.actor = device["id"]
    retry = request.app.state.device_limit.take(device["id"])
    if retry:
        reject(429, "RATE_LIMITED", {"Retry-After": str(retry)})
    return device


@router.get("/config")
def device_config(request: Request, conn: Db):
    device = require_device(request, conn)
    services.audit(conn, device["id"], "device_contact", utc_now(), request.state.request_id, device_id=device["id"])
    return {
        "device_id": device["id"], "config_version": device["version"], "enabled": bool(device["enabled"]),
        "sample_interval_seconds": 10, "rights_ttl_seconds": 600,
    }


@router.post("/measurements", status_code=201)
def measurements(data: Measurement, request: Request, conn: Db):
    device = require_device(request, conn)
    settings = request.app.state.settings
    is_simulator = settings.simulation_enabled and device["id"] == settings.simulation_id
    if data.simulated != is_simulator:
        reject(403, "FORBIDDEN")
    status, body = services.save_measurement(
        conn, device["id"], data.model_dump(mode="json"), utc_now(), request.state.request_id,
    )
    if status == 403:
        reject(403, "DEVICE_DISABLED")
    if status == 409:
        reject(409, "SEQUENCE_CONFLICT")
    return JSONResponse(body, status_code=status)
