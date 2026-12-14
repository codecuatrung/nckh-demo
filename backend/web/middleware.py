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
from backend.infrastructure.security import RateLimiter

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
    elif path.startswith("/vendor/"):
        response.headers.setdefault("Cache-Control", "public, max-age=604800")

def problem(
    status: int,
    title: str,
    detail: str,
    instance: str,
    *,
    extra: dict | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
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
    resp_headers = {"X-Request-Id": rid}
    if status == 401:
        resp_headers["WWW-Authenticate"] = "Bearer"
    if headers:
        resp_headers.update(headers)
    return JSONResponse(status_code=status, content=body, media_type="application/problem+json", headers=resp_headers)

def _rate_limit_bucket(method: str, path: str) -> str | None:
    if method == "POST" and path == "/api/v1/ai/chat":
        return "ai_chat"
    if path.endswith(("/item/evaluation", "/item/sensitivity", "/item/simulation", "/research/runs")):
        return "ml_heavy"
    if method == "POST" and (
        path.endswith(("/datasets", "/datasets/ingest", "/datasets/ingest/preview", "/datasets/upload-excel"))
    ):
        return "dataset_upload"
    return None

def _rate_limit_key(request: Request, bucket: str) -> str:
    ip = request.client.host if request.client else "local"
    auth = request.headers.get("authorization", "")
    user_tag = auth[-16:] if auth.lower().startswith("bearer ") and len(auth) > 20 else "anon"
    return f"{bucket}:{ip}:{user_tag}"

def register_handlers(app: FastAPI) -> None:
    app.state.rate_limiters = {
        "ai_chat": RateLimiter(max_requests=20, window_seconds=60),
        "ml_heavy": RateLimiter(max_requests=20, window_seconds=60),
        "dataset_upload": RateLimiter(max_requests=20, window_seconds=60),
    }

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
        bucket = _rate_limit_bucket(request.method, request.url.path)
        if bucket:
            limiter = request.app.state.rate_limiters.get(bucket)
            if limiter is not None:
                retry_after = limiter.check(_rate_limit_key(request, bucket))
                if retry_after > 0:
                    resp = problem(
                        429,
                        "Quá nhiều yêu cầu",
                        f"Bạn đang gửi yêu cầu quá nhanh. Vui lòng thử lại sau {retry_after} giây.",
                        request.url.path,
                        headers={"Retry-After": str(retry_after)},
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
        return problem(exc.status, exc.title, exc.detail, request.url.path, headers=exc.headers)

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
