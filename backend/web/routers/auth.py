"""Endpoints xác thực và thông tin người dùng hiện tại (/api/v1/auth/*, /api/v1/me)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from backend.application import permissions
from backend.application.contracts import ChangePasswordRequest, LoginRequest
from backend.application.users import AuthService, Principal
from backend.web.deps import (
    client_ip,
    get_auth_service,
    optional_principal,
    require_authenticated,
)

router = APIRouter(prefix="/api/v1", tags=["Auth"])


@router.post("/auth/login")
def login(
    payload: LoginRequest,
    request: Request,
    auth: AuthService = Depends(get_auth_service),
):
    return auth.login(payload.username, payload.password, ip=client_ip(request))


@router.post("/auth/change-password")
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    principal: Principal = Depends(require_authenticated),
    auth: AuthService = Depends(get_auth_service),
):
    auth.change_password(principal, payload.currentPassword, payload.newPassword, ip=client_ip(request))
    return {"changed": True}


@router.get("/me")
def me(principal: Principal = Depends(optional_principal)):
    screens = [
        screen.__dict__
        for screen in permissions.SCREENS
        if screen.route and principal.has(screen.key)
    ]
    return {**principal.to_dict(), "screens": screens}
