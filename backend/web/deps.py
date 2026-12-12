"""Dependencies xác thực (Bearer JWT + tương thích HTTP Basic) và kiểm tra quyền màn hình."""

from __future__ import annotations

import base64

from fastapi import Depends, Request

from backend.application.exceptions import Forbidden, Unauthorized
from backend.application.users import ANONYMOUS, AuthService, Principal
from backend.infrastructure.app_db import AppDatabase

def get_auth_service(request: Request) -> AuthService:
    return request.app.state.auth

def get_app_db(request: Request) -> AppDatabase:
    return request.app.state.app_db

def client_ip(request: Request) -> str | None:
    trust_proxy = getattr(getattr(request.app.state, "settings", None), "trust_proxy_headers", True)
    if trust_proxy:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None

def optional_principal(
    request: Request,
    auth: AuthService = Depends(get_auth_service),
) -> Principal:
    header = request.headers.get("authorization")
    if not header:
        return ANONYMOUS
    scheme, _, credential = header.partition(" ")
    scheme_low = scheme.lower()
    if scheme_low == "bearer":
        return auth.authenticate_bearer(credential.strip())
    if scheme_low == "basic":
        try:
            decoded = base64.b64decode(credential.strip()).decode("utf-8")
            username, _, password = decoded.partition(":")
        except Exception as error:
            raise Unauthorized("Thông tin xác thực Basic không hợp lệ.") from error
        return auth.authenticate_credentials(username, password, ip=client_ip(request))
    raise Unauthorized("Phương thức xác thực không được hỗ trợ.")

def require_authenticated(principal: Principal = Depends(optional_principal)) -> Principal:
    if principal.is_anonymous:
        raise Unauthorized("Vui lòng đăng nhập để thực hiện thao tác này.")
    return principal

def require_permission(permission: str):
    def dependency(principal: Principal = Depends(require_authenticated)) -> Principal:
        if not principal.has(permission):
            raise Forbidden(f"Tài khoản không có quyền '{permission}'.")
        return principal

    return dependency
