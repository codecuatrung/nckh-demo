"""Middleware log yêu cầu HTTP có request-id và bộ xử lý lỗi chuẩn ProblemDetails (RFC 9457)."""

from __future__ import annotations

import logging
import time
import uuid

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from backend.application.exceptions import AppError
from backend.infrastructure.logging_setup import request_id

logger = logging.getLogger("backend.http")


def problem(status: int, title: str, detail: str, instance: str, *, extra: dict | None = None) -> JSONResponse:
    body = {
        "type": f"about:blank",
        "title": title,
        "status": status,
        "detail": detail,
        "instance": instance,
        "traceId": request_id.get(),
    }
    if extra:
        body.update(extra)
    headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
    return JSONResponse(status_code=status, content=body, media_type="application/problem+json", headers=headers)


def register_handlers(app: FastAPI) -> None:
    @app.middleware("http")
    async def request_logging(request: Request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        token = request_id.set(rid)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            duration = round((time.perf_counter() - started) * 1000, 1)
            logger.exception("Unhandled error", extra={"method": request.method, "path": request.url.path, "ms": duration})
            request_id.reset(token)
            raise
        duration = round((time.perf_counter() - started) * 1000, 1)
        response.headers["X-Request-Id"] = rid
        if request.url.path.startswith("/api/") or request.url.path.startswith("/health"):
            logger.info(
                "HTTP request",
                extra={"method": request.method, "path": request.url.path,
                       "status": response.status_code, "ms": duration},
            )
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
        return problem(422, "Dữ liệu đầu vào chưa hợp lệ", "Vui lòng kiểm tra lại các trường đã nhập.",
                       request.url.path, extra={"errors": errors})

    @app.exception_handler(Exception)
    async def handle_unexpected(request: Request, exc: Exception):
        return problem(500, "Lỗi hệ thống nội bộ", "Máy chủ gặp sự cố khi xử lý yêu cầu.", request.url.path)
