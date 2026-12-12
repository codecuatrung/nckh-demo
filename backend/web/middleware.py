"""Middleware bảo mật HTTP, log yêu cầu có request-id & thời gian thực thi, và lỗi chuẩn RFC 9457 (ProblemDetails)."""

from __future__ import annotations

import logging
import re
import time
import uuid

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from backend.application.exceptions import AppError
from backend.infrastructure.logging_setup import request_id

logger = logging.getLogger("backend.http")

_SAFE_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_SLOW_REQUEST_MS = 2000.0
_NO_STORE_PREFIXES = (
    "/api/v1/auth",
    "/api/v1/users",
    "/api/v1/roles",
    "/api/v1/audit-logs",
    "/api/v1/system/backup",
    "/api/v1/system/diagnostics",
)
_APP_CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; "
    "font-src 'self' data:; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "frame-ancestors 'none'"
)

def _sanitize_request_id(raw: str | None) -> str:
    if raw and _SAFE_REQUEST_ID.match(raw.strip()):
        return raw.strip()
    return uuid.uuid4().hex[:12]

def _apply_security_headers(response, request: Request, rid: str, duration_ms: float | None = None) -> None:
    path = request.url.path
    response.headers["X-Request-Id"] = rid
    if duration_ms is not None:
        response.headers["X-Process-Time-Ms"] = f"{duration_ms:.1f}"
        response.headers["Server-Timing"] = f"app;dur={duration_ms:.1f}"
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("X-Permitted-Cross-Domain-Policies", "none")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    is_https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "").lower() == "https"
    if is_https:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    if not path.startswith(("/docs", "/redoc", "/openapi.json")):
        response.headers.setdefault("Content-Security-Policy", _APP_CSP)
    if path.startswith(_NO_STORE_PREFIXES):
        response.headers["Cache-Control"] = "no-store"

def problem(status: int, title: str, detail: str, instance: str, *, extra: dict | None = None) -> JSONResponse:
    rid = request_id.get() or uuid.uuid4().hex[:12]
    body = {
        "type": "about:blank",
        "title": title,
        "status": status,
        "detail": detail,
        "instance": instance,
        "traceId": rid,
    }
    if extra:
        body.update(extra)
    headers = {"X-Request-Id": rid}
    if status == 401:
        headers["WWW-Authenticate"] = "Bearer"
    return JSONResponse(status_code=status, content=body, media_type="application/problem+json", headers=headers)

def register_handlers(app: FastAPI) -> None:
    @app.middleware("http")
    async def request_logging(request: Request, call_next):
        rid = _sanitize_request_id(request.headers.get("x-request-id"))
        token = request_id.set(rid)
        started = time.perf_counter()
        max_bytes = getattr(request.app.state.settings, "max_upload_mb", 20) * 1024 * 1024
        content_len = request.headers.get("content-length")
        if content_len and content_len.isdigit() and int(content_len) > max_bytes:
            resp = problem(
                413,
                "Dữ liệu tải lên quá lớn",
                f"Kích thước yêu cầu vượt quá giới hạn tối đa {max_bytes // (1024 * 1024)} MB của máy chủ.",
                request.url.path,
            )
            _apply_security_headers(resp, request, rid, 0.0)
            request_id.reset(token)
            return resp
        try:
            response = await call_next(request)
        except Exception:
            duration = round((time.perf_counter() - started) * 1000, 1)
            logger.exception(
                "Unhandled error",
                extra={"method": request.method, "path": request.url.path, "ms": duration},
            )
            request_id.reset(token)
            raise
        duration = round((time.perf_counter() - started) * 1000, 1)
        _apply_security_headers(response, request, rid, duration)
        if request.url.path.startswith("/api/") or request.url.path.startswith("/health"):
            log_extra = {
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "ms": duration,
            }
            if duration >= _SLOW_REQUEST_MS:
                log_extra["slow"] = True
                logger.warning("Slow HTTP request", extra=log_extra)
            else:
                logger.info("HTTP request", extra=log_extra)
        request_id.reset(token)
        return response

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError):
        return problem(exc.status, exc.title, exc.detail, request.url.path)

    @app.exception_handler(HTTPException)
    async def handle_http_exception(request: Request, exc: HTTPException):
        detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
        return problem(exc.status_code, "Yêu cầu không thành công", detail, request.url.path)

    @app.exception_handler(RequestValidationError)
    async def handle_validation(request: Request, exc: RequestValidationError):
        errors = [{"loc": list(err.get("loc", [])), "msg": err.get("msg", "")} for err in exc.errors()]
        return problem(
            422,
            "Dữ liệu đầu vào chưa hợp lệ",
            "Vui lòng kiểm tra lại các trường đã nhập.",
            request.url.path,
            extra={"errors": errors},
        )

    @app.exception_handler(Exception)
    async def handle_unexpected(request: Request, exc: Exception):
        logger.exception("Unhandled application exception", extra={"path": request.url.path})
        return problem(500, "Lỗi hệ thống nội bộ", "Máy chủ gặp sự cố khi xử lý yêu cầu.", request.url.path)
