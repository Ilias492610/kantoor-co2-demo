from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import UUID4
from starlette.exceptions import HTTPException

from . import accounts, db, device_api, services
from .http import Db, LimitBody, configure_logging, http_error, reject, request_boundary, utc_now, validation_error
from .models import ApiBody, DeviceAdminUpdate, DeviceConfigUpdate, Login, UserCreate, parse_utc
from .security import MinuteLimiter
from .settings import Settings

_ROOT = Path(__file__).resolve().parents[2]
_TEMPLATES = Jinja2Templates(directory=_ROOT / "web" / "templates")


def create_app(settings: Settings | None = None):
    settings = settings or Settings.from_env()
    login_limit = MinuteLimiter(5)

    @asynccontextmanager
    async def startup(_app):
        configure_logging()
        db.migrate(settings.path)
        accounts.dummy_hash()
        yield

    app = FastAPI(title="CO₂-meter voor de kantoorkamer", lifespan=startup)
    app.state.settings = settings
    app.state.device_limit = MinuteLimiter(120)
    app.add_middleware(LimitBody)
    app.middleware("http")(request_boundary)
    app.add_exception_handler(RequestValidationError, validation_error)
    app.add_exception_handler(HTTPException, http_error)
    app.mount("/static", StaticFiles(directory=_ROOT / "web" / "static", check_dir=False), name="static")

    def optional_user(request, conn, now):
        session = accounts.read_session(conn, request.cookies.get("sid"), now)
        if session and session["user_id"] and session["active"]:
            request.state.actor = session["user_id"]
            return session
        return None

    def require_user(request, conn, now, *, mutation=False, admin=False):
        session = optional_user(request, conn, now)
        if not session:
            reject(401, "AUTH_REQUIRED")
        if admin and session["role"] != "ADMIN":
            reject(403, "FORBIDDEN")
        if mutation:
            require_csrf(request, session)
        return session

    def require_csrf(request, session):
        if not accounts.good_csrf(session, request.cookies.get("csrf_token"), request.headers.get("X-CSRF-Token"),
                                  request.headers.get("Origin"), settings.origin):
            reject(403, "CSRF_FAILED")

    def visible_or_404(conn, user, device_id):
        device = services.owned_device(conn, user, device_id)
        if not device:
            reject(404, "NOT_FOUND")
        return device

    def template(request, filename, page, user=None, **context):
        return _TEMPLATES.TemplateResponse(
            request=request, name=filename, context={"page": page, "user": user, **context},
        )

    @app.get("/", include_in_schema=False)
    def home():
        return RedirectResponse("/dashboard", status_code=303)

    @app.get("/login", include_in_schema=False)
    def login_page(request: Request, conn: Db):
        now = utc_now()
        if optional_user(request, conn, now):
            return RedirectResponse("/dashboard", status_code=303)
        with db.write(conn):
            conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (db.utc_text(now),))
            previous = accounts.read_session(conn, request.cookies.get("sid"), now)
            if previous and previous["user_id"] is None:
                conn.execute("DELETE FROM sessions WHERE id_hash = ?", (previous["id_hash"],))
            sid, csrf = accounts.new_session(conn, None, now, accounts.PRELOGIN_AGE)
        response = template(request, "login.html", "login")
        accounts.set_session_cookies(response, sid, csrf, accounts.PRELOGIN_AGE)
        return response

    @app.get("/dashboard", include_in_schema=False)
    def dashboard_page(request: Request, conn: Db):
        session = optional_user(request, conn, utc_now())
        if not session:
            return RedirectResponse("/login", status_code=303)
        return template(request, "dashboard.html", "dashboard", accounts.public_user(session))

    @app.get("/devices/{device_id}/settings", include_in_schema=False)
    def settings_page(request: Request, conn: Db, device_id: UUID4):
        session = optional_user(request, conn, utc_now())
        if not session:
            return RedirectResponse("/login", status_code=303)
        visible_or_404(conn, session, str(device_id))
        return template(request, "settings.html", "settings", accounts.public_user(session), device_id=str(device_id))

    @app.get("/admin/devices", include_in_schema=False)
    def admin_page(request: Request, conn: Db):
        session = optional_user(request, conn, utc_now())
        if not session:
            return RedirectResponse("/login", status_code=303)
        if session["role"] != "ADMIN":
            reject(403, "FORBIDDEN")
        return template(request, "admin_devices.html", "admin", accounts.public_user(session))

    @app.post("/api/v1/auth/login")
    def login(data: Login, request: Request, conn: Db):
        now = utc_now()
        prelogin = accounts.read_session(conn, request.cookies.get("sid"), now)
        if not prelogin or prelogin["user_id"] is not None:
            reject(401, "AUTH_REQUIRED")
        require_csrf(request, prelogin)
        client = request.client.host if request.client else "unknown"
        retry = login_limit.take(client)
        if retry:
            reject(429, "RATE_LIMITED", {"Retry-After": str(retry)})
        user = accounts.user_by_email(conn, data.email)
        hash_value = user["password_hash"] if user and user["active"] else None
        if not accounts.correct_password(hash_value, data.password):
            reject(401, "INVALID_CREDENTIALS")
        login_limit.forgive(client)

        with db.write(conn):
            used = conn.execute(
                "DELETE FROM sessions WHERE id_hash = ? AND user_id IS NULL AND expires_at > ?",
                (prelogin["id_hash"], db.utc_text(now)),
            )
            if used.rowcount != 1:
                reject(401, "AUTH_REQUIRED")
            sid, csrf = accounts.new_session(conn, user["id"], now, accounts.SESSION_AGE)
            services.audit(conn, user["id"], "login", now, request.state.request_id)

        response = JSONResponse({"user": accounts.public_user(user), "csrf_token": csrf})
        accounts.set_session_cookies(response, sid, csrf, accounts.SESSION_AGE)
        return response

    @app.post("/api/v1/auth/logout", status_code=204)
    def logout(data: ApiBody, request: Request, conn: Db):
        now = utc_now()
        user = require_user(request, conn, now, mutation=True)
        with db.write(conn):
            conn.execute("DELETE FROM sessions WHERE id_hash = ?", (user["id_hash"],))
            services.audit(conn, user["id"], "logout", now, request.state.request_id)
        response = Response(status_code=204)
        accounts.clear_session_cookies(response)
        return response

    @app.get("/api/v1/devices")
    def devices(request: Request, conn: Db):
        now = utc_now()
        user = require_user(request, conn, now)
        return {"items": services.visible_devices(conn, user, now, settings.simulation_id)}

    @app.get("/api/v1/devices/{device_id}/measurements")
    def history(request: Request, conn: Db, device_id: UUID4,
                from_at: Annotated[str | None, Query(alias="from")] = None,
                to_at: Annotated[str | None, Query(alias="to")] = None,
                limit: Annotated[int, Query(ge=1, le=500)] = 100,
                before_id: Annotated[int | None, Query(ge=1, le=9223372036854775807)] = None):
        now = utc_now()
        user = require_user(request, conn, now)
        visible_or_404(conn, user, str(device_id))
        try:
            end = parse_utc(to_at) if to_at is not None else now
            start = parse_utc(from_at) if from_at is not None else end - timedelta(days=1)
        except (ValueError, OverflowError):
            reject(422, "VALIDATION_ERROR")
        if not timedelta(0) < end - start <= timedelta(days=31):
            reject(422, "VALIDATION_ERROR")
        return services.measurement_history(conn, str(device_id), start, end, limit, before_id)

    @app.patch("/api/v1/devices/{device_id}/config")
    def update_config(device_id: UUID4, data: DeviceConfigUpdate, request: Request, conn: Db):
        now = utc_now()
        user = require_user(request, conn, now, mutation=True)
        device_id = str(device_id)
        with db.write(conn):
            visible_or_404(conn, user, device_id)
            written = conn.execute(
                "UPDATE configurations SET version = version + 1, co2_limit_ppm = ?, updated_at = ? "
                "WHERE device_id = ? AND version = ?",
                (data.co2_limit_ppm, db.utc_text(now), device_id, data.version),
            )
            if written.rowcount != 1:
                reject(409, "CONFIG_CONFLICT")
            services.audit(conn, user["id"], "config_updated", now, request.state.request_id, device_id=device_id,
                           details={"version": data.version + 1, "co2_limit_ppm": data.co2_limit_ppm})
        return {"config_version": data.version + 1, "co2_limit_ppm": data.co2_limit_ppm}

    @app.patch("/api/v1/admin/devices/{device_id}")
    def update_device(device_id: UUID4, data: DeviceAdminUpdate, request: Request, conn: Db):
        now = utc_now()
        user = require_user(request, conn, now, mutation=True, admin=True)
        device_id = str(device_id)
        with db.write(conn):
            current = visible_or_404(conn, user, device_id)
            enabled = current["enabled"] if data.enabled is None else int(data.enabled)
            owner_id = str(data.owner_id) if data.owner_id else current["owner_id"]
            name = data.name if data.name is not None else current["name"]
            if data.owner_id and conn.execute(
                "SELECT 1 FROM users WHERE id = ? AND active = 1", (owner_id,),
            ).fetchone() is None:
                reject(422, "VALIDATION_ERROR")
            conn.execute(
                "UPDATE devices SET enabled = ?, owner_id = ?, name = ? WHERE id = ?",
                (enabled, owner_id, name, device_id),
            )
            conn.execute(
                "UPDATE configurations SET version = version + 1, updated_at = ? WHERE device_id = ?",
                (db.utc_text(now), device_id),
            )
            services.audit(conn, user["id"], "device_updated", now, request.state.request_id, device_id=device_id,
                           details={"enabled": bool(enabled)})
            updated = visible_or_404(conn, user, device_id)
            return services.device_summary(conn, updated, now, settings.simulation_id, admin=True)

    @app.get("/api/v1/admin/users")
    def list_users(request: Request, conn: Db):
        require_user(request, conn, utc_now(), admin=True)
        users = conn.execute("SELECT id, email, role, active FROM users WHERE active = 1 ORDER BY email LIMIT 500")
        return {"items": [accounts.public_user(user) for user in users]}

    @app.post("/api/v1/admin/users", status_code=201)
    def add_user(data: UserCreate, request: Request, conn: Db):
        now = utc_now()
        user = require_user(request, conn, now, mutation=True, admin=True)
        encoded = accounts.password_hash(data.password)
        with db.write(conn):
            if accounts.user_by_email(conn, data.email):
                reject(409, "EMAIL_EXISTS")
            created = accounts.create_user(conn, data, encoded)
            services.audit(conn, user["id"], "user_created", now, request.state.request_id,
                           details={"user_id": created["id"], "role": created["role"]})
        return created

    app.include_router(device_api.router)
    return app


app = create_app()
