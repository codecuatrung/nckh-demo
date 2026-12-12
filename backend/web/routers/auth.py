"""Endpoints xác thực phiên (login, refresh rotation, logout thu hồi token, đổi mật khẩu, /me)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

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


class RefreshRequest(BaseModel):
    refreshToken: str = Field(min_length=16, max_length=512)


class LogoutRequest(BaseModel):
    refreshToken: str | None = Field(default=None, max_length=512)
    allSessions: bool = False


def _extract_bearer(request: Request) -> str | None:
    header = request.headers.get("authorization") or ""
    scheme, _, token = header.partition(" ")
    return token.strip() if scheme.lower() == "bearer" and token.strip() else None


@router.post("/auth/login")
def login(
    payload: LoginRequest,
    request: Request,
    auth: AuthService = Depends(get_auth_service),
):
    return auth.login(payload.username, payload.password, ip=client_ip(request))


@router.post("/auth/refresh")
def refresh_token(
    payload: RefreshRequest,
    request: Request,
    auth: AuthService = Depends(get_auth_service),
):
    return auth.refresh_session(payload.refreshToken, ip=client_ip(request))


@router.post("/auth/logout")
def logout(
    request: Request,
    payload: LogoutRequest | None = None,
    auth: AuthService = Depends(get_auth_service),
):
    body = payload or LogoutRequest()
    return auth.logout(
        _extract_bearer(request),
        body.refreshToken,
        all_sessions=body.allSessions,
        ip=client_ip(request),
    )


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
