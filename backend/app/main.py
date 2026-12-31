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

    app.include_router(device_api.router)
    return app


app = create_app()
