"""Endpoints hệ thống: /health/live, /health/ready và /api/v1/meta (tương tự LabMonitoring)."""

from __future__ import annotations

from datetime import datetime, timezone
import os
from platform import python_version
import time

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response

from backend.application import ai_assistant, planning
from backend.application.contracts import SystemProfileRequest
from backend.application.users import Principal
from backend.infrastructure.app_db import AppDatabase
from backend.infrastructure.sqlserver import dataset_store
from backend.settings import VERSION
from backend.web.deps import client_ip, get_app_db, require_permission
from config import APP_SHORT_TITLE, APP_TITLE
from inventory import native_fefo

router = APIRouter(tags=["System"])
_STARTED_AT = time.monotonic()

DEFAULT_PROFILE = {
    "unitName": "Bệnh viện Đa khoa · Quản lý Vật tư Y tế",
    "departmentName": "Khoa Dược – Phòng Vật tư & Thiết bị Y tế",
    "defaultDatasetLabel": "Kho chuẩn · Chu kỳ 2026",
}


@router.get("/health/live")
def health_live():
    return {"status": "Healthy", "timestamp": datetime.now(timezone.utc).isoformat()}


@router.get("/health/ready")
def health_ready(request: Request, db: AppDatabase = Depends(get_app_db)):
    checks: dict[str, dict] = {}
    healthy = True
    try:
        db.ping()
        checks["appDb"] = {"status": "Healthy"}
    except Exception as error:
        healthy = False
        checks["appDb"] = {"status": "Unhealthy", "error": str(error)}

    # SQL Server là tùy chọn khi chạy chế độ demo; báo trạng thái để giám sát.
    try:
        dataset_store.ping()
        checks["sqlServer"] = {"status": "Healthy"}
    except Exception:
        checks["sqlServer"] = {"status": "Degraded", "note": "Chế độ demo vẫn hoạt động."}

    status_code = 200 if healthy else 503
    return JSONResponse(
        status_code=status_code,
        content={"status": "Healthy" if healthy else "Unhealthy", "checks": checks},
    )


@router.get("/api/v1/meta")
def meta(request: Request):
    settings = request.app.state.settings
    return {
        "name": APP_SHORT_TITLE,
        "title": APP_TITLE,
        "version": VERSION,
        "environment": settings.environment,
        "python": python_version(),
        "serverUtc": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/api/v1/system/profile")
def get_profile(db: AppDatabase = Depends(get_app_db)):
    stored = db.get_system_settings()
    return {**DEFAULT_PROFILE, **{k: stored[k] for k in DEFAULT_PROFILE if k in stored}}


@router.put("/api/v1/system/profile")
def update_profile(
    payload: SystemProfileRequest,
    request: Request,
    actor: Principal = Depends(require_permission("users.manage")),
    db: AppDatabase = Depends(get_app_db),
):
    saved = db.save_system_settings(payload.model_dump())
    db.write_audit(
        username=actor.username,
        action="system.update_profile",
        entity="system",
        entity_id="profile",
        detail=payload.model_dump(),
        ip=client_ip(request),
    )
    return {**DEFAULT_PROFILE, **{k: saved[k] for k in DEFAULT_PROFILE if k in saved}}


@router.get("/api/v1/system/diagnostics")
def system_diagnostics(
    request: Request,
    _: Principal = Depends(require_permission("users.manage")),
    db: AppDatabase = Depends(get_app_db),
):
    """Bảng chẩn đoán kỹ thuật cho quản trị viên/lập trình viên (không tiết lộ bí mật)."""
    settings = request.app.state.settings
    return {
        "runtime": {
            "version": VERSION,
            "environment": settings.environment,
            "python": python_version(),
            "vercel": bool(os.environ.get("VERCEL")),
            "uptimeSeconds": round(time.monotonic() - _STARTED_AT, 1),
            "serverUtc": datetime.now(timezone.utc).isoformat(),
        },
        "database": db.diagnostics(),
        "cache": planning.cache_stats(),
        "engines": {
            "nativeFefo": native_fefo.allocate is not None,
            "aiAssistant": ai_assistant.status(settings),
            "sqlServerConfigured": bool(settings.sql_connection),
        },
        "security": {
            "authSecretConfigured": bool(settings.auth_secret),
            "tokenMinutes": settings.token_minutes,
            "loginMaxFailures": settings.login_max_failures,
            "loginLockSeconds": settings.login_lock_seconds,
            "corsOriginCount": len(settings.cors_origins),
        },
    }


@router.get("/api/v1/system/backup")
def download_backup(
    request: Request,
    actor: Principal = Depends(require_permission("users.manage")),
    db: AppDatabase = Depends(get_app_db),
):
    data = db.backup_bytes()
    db.write_audit(username=actor.username, action="system.backup", entity="system", ip=client_ip(request))
    return Response(
        content=data,
        media_type="application/octet-stream",
        headers={"Content-Disposition": 'attachment; filename="vattu_backup.sqlite3"'},
    )
