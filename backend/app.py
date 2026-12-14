"""Application factory: gắn tầng Infrastructure, Application, Middleware và Routers."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles

from backend.application.users import AuthService
from backend.infrastructure.app_db import AppDatabase
from backend.infrastructure.logging_setup import configure_logging
from backend.settings import AppSettings, VERSION
from backend.web.middleware import register_handlers
from backend.web.routers import admin, ai, analytics, auth, datasets, planning, research, system, usability
from config import APP_TITLE

def create_app(settings: AppSettings | None = None) -> FastAPI:
    settings = settings or AppSettings.from_env()
    configure_logging(json_output=not settings.is_development)

    app = FastAPI(
        title=APP_TITLE,
        version=VERSION,
        docs_url="/docs" if settings.is_development else None,
        redoc_url="/redoc" if settings.is_development else None,
        openapi_url="/openapi.json" if settings.is_development else None,
    )

    app_db = AppDatabase(settings.app_db)
    auth_service = AuthService(app_db, settings)
    auth_service.bootstrap()

    app.state.settings = settings
    app.state.app_db = app_db
    app.state.auth = auth_service

    app.add_middleware(GZipMiddleware, minimum_size=1000)

    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(settings.cors_origins),
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    register_handlers(app)

    # API chính có phiên bản (/api/v1/...) + hệ thống (/health/*)
    app.include_router(system.router)
    app.include_router(auth.router)
    app.include_router(admin.router)
    app.include_router(usability.router)
    app.include_router(ai.router)
    app.include_router(analytics.router)
    app.include_router(datasets.build_router("/api/v1"))
    app.include_router(research.build_router("/api/v1"))
    app.include_router(planning.build_router("/api/v1"))

    # Tương thích ngược cho /api/... (VatTuTieuHao.Cli và phiên bản cũ)
    app.include_router(datasets.build_router("/api", include_in_schema=False))
    app.include_router(research.build_router("/api", include_in_schema=False))
    app.include_router(planning.build_router("/api", include_in_schema=False))

    frontend = Path(__file__).resolve().parents[1] / "frontend"
    if frontend.is_dir():
        app.mount("/", StaticFiles(directory=frontend, html=True), name="frontend")

    return app
