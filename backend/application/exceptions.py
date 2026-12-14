"""Ngoại lệ tầng Application — tầng Api ánh xạ sang ProblemDetails (RFC 9457)."""

class AppError(Exception):
    status = 400
    title = "Yêu cầu không hợp lệ"

    def __init__(self, detail: str, *, headers: dict[str, str] | None = None):
        super().__init__(detail)
        self.detail = detail
        self.headers = headers or {}

class ValidationFailed(AppError):
    status = 422
    title = "Dữ liệu chưa hợp lệ"

class NotFound(AppError):
    status = 404
    title = "Không tìm thấy"

class Conflict(AppError):
    status = 409
    title = "Xung đột dữ liệu"

class Unauthorized(AppError):
    status = 401
    title = "Chưa xác thực"

class Forbidden(AppError):
    status = 403
    title = "Không có quyền"

class TooManyRequests(AppError):
    status = 429
    title = "Quá nhiều yêu cầu"

    def __init__(self, detail: str, *, retry_after: int | None = None):
        headers = {"Retry-After": str(max(1, int(retry_after)))} if retry_after is not None else None
        super().__init__(detail, headers=headers)
        self.retry_after = retry_after

class ServiceUnavailable(AppError):
    status = 503
    title = "Dịch vụ chưa sẵn sàng"
