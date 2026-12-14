"""Endpoints quản trị: vai trò/màn hình, người dùng, và nhật ký hệ thống (phân trang)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request

from backend.application import permissions
from backend.application.contracts import (
    CreateUserRequest,
    ResetPasswordRequest,
    UpdateUserRequest,
)
from backend.application.users import AuthService, Principal
from backend.infrastructure.app_db import AppDatabase
from backend.web.deps import (
    client_ip,
    get_app_db,
    get_auth_service,
    require_permission,
)

router = APIRouter(prefix="/api/v1", tags=["Admin"])

@router.get("/roles")
def get_roles(_: Principal = Depends(require_permission("roles.view"))):
    return permissions.catalog()

@router.get("/users")
def list_users(
    _: Principal = Depends(require_permission("users.manage")),
    auth: AuthService = Depends(get_auth_service),
):
    return {"items": auth.list_users()}

@router.post("/users", status_code=201)
def create_user(
    payload: CreateUserRequest,
    request: Request,
    actor: Principal = Depends(require_permission("users.manage")),
    auth: AuthService = Depends(get_auth_service),
):
    return auth.create_user(
        actor, payload.username, payload.displayName, payload.role, payload.password,
        ip=client_ip(request),
    )

@router.patch("/users/{username}")
def update_user(
    username: str,
    payload: UpdateUserRequest,
    request: Request,
    actor: Principal = Depends(require_permission("users.manage")),
    auth: AuthService = Depends(get_auth_service),
):
    return auth.update_user(
        actor, username, display_name=payload.displayName, role=payload.role,
        is_active=payload.isActive, ip=client_ip(request),
    )

@router.post("/users/{username}/reset-password")
def reset_password(
    username: str,
    payload: ResetPasswordRequest,
    request: Request,
    actor: Principal = Depends(require_permission("users.manage")),
    auth: AuthService = Depends(get_auth_service),
):
    auth.reset_password(actor, username, payload.newPassword, ip=client_ip(request))
    return {"reset": True}

@router.get("/audit-logs")
def get_audit_logs(
    page: int = Query(1, ge=1),
    pageSize: int = Query(25, ge=1, le=200),
    action: str | None = Query(None),
    username: str | None = Query(None),
    search: str | None = Query(None),
    _: Principal = Depends(require_permission("audit.view")),
    db: AppDatabase = Depends(get_app_db),
):
    items, total = db.query_audit(
        page=page, page_size=pageSize, action=action, username=username, search=search,
    )
    return {
        "items": items,
        "total": total,
        "page": page,
        "pageSize": pageSize,
        "actions": db.audit_actions(),
    }

@router.get("/audit-logs/verify")
def verify_audit_logs(
    _: Principal = Depends(require_permission("audit.view")),
    db: AppDatabase = Depends(get_app_db),
):
    return db.verify_audit_chain()
