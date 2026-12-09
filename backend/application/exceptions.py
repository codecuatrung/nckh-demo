"""Ngoại lệ tầng Application — tầng Api ánh xạ sang ProblemDetails (RFC 9457)."""


class AppError(Exception):
    status = 400
    title = "Yêu cầu không hợp lệ"

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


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


class ServiceUnavailable(AppError):
    status = 503
    title = "Dịch vụ chưa sẵn sàng"
