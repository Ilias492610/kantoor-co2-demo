import logging
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from ipaddress import ip_address
from typing import Annotated
from uuid import uuid4

from fastapi import Depends, Request
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from . import db
from .services import audit

MESSAGES = {
    "AUTH_REQUIRED": "Log eerst in.",
    "INVALID_CREDENTIALS": "Dit e-mailadres en wachtwoord kloppen niet.",
    "INVALID_DEVICE_KEY": "De apparaatsleutel is ongeldig.",
    "FORBIDDEN": "Je hebt geen toegang tot deze actie.",
    "CSRF_FAILED": "Vernieuw de pagina en probeer opnieuw.",
    "DEVICE_DISABLED": "Dit toestel is uitgeschakeld.",
    "HTTPS_REQUIRED": "Gebruik een beveiligde HTTPS-verbinding.",
    "NOT_FOUND": "Dit onderdeel is niet gevonden.",
    "CONFIG_CONFLICT": "De instelling is intussen gewijzigd. Laad de pagina opnieuw.",
    "SEQUENCE_CONFLICT": "Er is al een andere meting met dit volgnummer.",
    "EMAIL_EXISTS": "Er bestaat al een account met dit e-mailadres.",
    "VALIDATION_ERROR": "Controleer de invoer.",
    "PAYLOAD_TOO_LARGE": "De inhoud is te groot.",
    "RATE_LIMITED": "Wacht even en probeer opnieuw.",
    "STORAGE_UNAVAILABLE": "De opslag is tijdelijk niet bereikbaar.",
    "METHOD_NOT_ALLOWED": "Deze methode is hier niet toegestaan.",
    "INTERNAL_ERROR": "Er ging iets mis.",
}
logger = logging.getLogger("kantoorco2")


def utc_now():
    return datetime.now(UTC)


def connection(request: Request):
    with closing(db.connect(request.app.state.settings.path)) as conn:
        yield conn


Db = Annotated[sqlite3.Connection, Depends(connection)]


def configure_logging():
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False


def problem(request, status, code, headers=None):
    return JSONResponse(
        status_code=status,
        content={"error": {"code": code, "message": MESSAGES[code], "request_id": request.state.request_id}},
        headers=headers,
    )


def reject(status, code, headers=None):
    raise HTTPException(status_code=status, detail=code, headers=headers)


def loopback(host):
    try:
        return ip_address(host or "").is_loopback
    except ValueError:
        return False


async def request_boundary(request, call_next):
    request.state.request_id = str(uuid4())
    request.state.actor = "anonymous"
    host = request.client.host if request.client else None
    if request.url.scheme != "https" and not loopback(host):
        response = problem(request, 403, "HTTPS_REQUIRED")
    else:
        try:
            response = await call_next(request)
        except sqlite3.OperationalError:
            logger.error('{"event_type":"storage_unavailable","request_id":"%s"}', request.state.request_id)
            response = problem(request, 503, "STORAGE_UNAVAILABLE")
        except Exception:
            logger.error('{"event_type":"internal_error","request_id":"%s"}', request.state.request_id)
            response = problem(request, 500, "INTERNAL_ERROR")

    response.headers["X-Request-ID"] = request.state.request_id
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["X-Frame-Options"] = "DENY"
    return response


async def validation_error(request, _exception):
    return problem(request, 422, "VALIDATION_ERROR")


def http_error(request, exception):
    code = exception.detail
    if not isinstance(code, str) or code not in MESSAGES:
        code = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}.get(exception.status_code, "INTERNAL_ERROR")
    if exception.status_code in {401, 403}:
        with closing(db.connect(request.app.state.settings.path)) as conn:
            audit(conn, request.state.actor, "access_denied", utc_now(), request.state.request_id,
                  details={"code": code})
    return problem(request, exception.status_code, code, exception.headers)


class LimitBody:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if (scope["type"] != "http" or not scope["path"].startswith("/api/v1/")
                or scope["method"] not in {"POST", "PATCH"}):
            await self.app(scope, receive, send)
            return

        limit = 2048 if scope["path"] == "/api/v1/device/measurements" else 8192
        body = bytearray()
        while True:
            event = await receive()
            if event["type"] == "http.disconnect":
                return
            part = event.get("body", b"")
            if len(body) + len(part) > limit:
                response = problem(Request(scope), 413, "PAYLOAD_TOO_LARGE")
                await response(scope, receive, send)
                return
            body.extend(part)
            if not event.get("more_body"):
                break

        async def bounded_receive():
            nonlocal body
            if body is None:
                return await receive()
            event = {"type": "http.request", "body": bytes(body), "more_body": False}
            body = None
            return event

        await self.app(scope, bounded_receive, send)
