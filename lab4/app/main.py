import os
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI

from app import api
from app.database import DEFAULT_DB_PATH, init_db
from app.models import utc_now
from app.service import RequestService
from app.triage import Triage, triage_from_env


def create_app(
    db_path: str | Path | None = None,
    clock: Callable[[], datetime] = utc_now,
    triage: Triage | None = None,
) -> FastAPI:
    path = Path(db_path or os.environ.get("APP_DB_PATH") or DEFAULT_DB_PATH)
    init_db(path)
    app = FastAPI(
        title="Сервіс студентських звернень",
        version="lab04",
        description="Локальний REST API за специфікацією ЛР1 (docs/api-contract.md).",
    )
    if triage is None:
        triage = triage_from_env()
    app.state.service = RequestService(path, clock, triage)
    app.include_router(api.router)
    api.install_error_handlers(app)
    return app
