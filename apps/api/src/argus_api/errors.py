"""Lỗi theo chuẩn RFC 9457 (Problem Details) — không bao giờ lộ stack trace (khắc phục S10)."""

from __future__ import annotations

from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = structlog.get_logger(__name__)
PROBLEM_JSON = "application/problem+json"


class AppError(Exception):
    """Lỗi nghiệp vụ có thông điệp an toàn để hiển thị cho người dùng."""

    status: int = 400
    code: str = "bad_request"
    title: str = "Yêu cầu không hợp lệ"

    def __init__(self, detail: str | None = None, *, extra: dict[str, Any] | None = None) -> None:
        super().__init__(detail or self.title)
        self.detail = detail or self.title
        self.extra = extra or {}


class NotFound(AppError):
    status, code, title = 404, "not_found", "Không tìm thấy"


class Conflict(AppError):
    status, code, title = 409, "conflict", "Xung đột dữ liệu"


class Unauthorized(AppError):
    status, code, title = 401, "unauthorized", "Chưa xác thực"


class Forbidden(AppError):
    status, code, title = 403, "forbidden", "Không có quyền"


class TooManyRequests(AppError):
    status, code, title = 429, "rate_limited", "Quá nhiều yêu cầu"


class InvalidTransition(AppError):
    status, code, title = 409, "invalid_transition", "Chuyển trạng thái không hợp lệ"


class Unprocessable(AppError):
    status, code, title = 422, "unprocessable", "Dữ liệu không xử lý được"


class ServiceUnavailable(AppError):
    status, code, title = 503, "service_unavailable", "Chức năng tạm thời không khả dụng"


def _problem(
    status: int, code: str, title: str, detail: str, request: Request, **extra: Any
) -> JSONResponse:
    body: dict[str, Any] = {
        "type": f"https://argus.local/problems/{code}",
        "title": title,
        "status": status,
        "detail": detail,
        "instance": request.url.path,
        "request_id": getattr(request.state, "request_id", None),
    }
    body.update(extra)
    return JSONResponse(body, status_code=status, media_type=PROBLEM_JSON)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError) -> JSONResponse:
        return _problem(exc.status, exc.code, exc.title, exc.detail, request, **exc.extra)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return _problem(exc.status_code, "http_error", "Lỗi HTTP", str(exc.detail), request)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            {"loc": list(e.get("loc", [])), "msg": e.get("msg", ""), "type": e.get("type", "")}
            for e in exc.errors()
        ]
        return _problem(
            422,
            "validation_error",
            "Dữ liệu không hợp lệ",
            "Kiểm tra các trường",
            request,
            errors=errors,
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled_error", path=request.url.path)
        return _problem(
            500, "internal_error", "Lỗi hệ thống", "Đã xảy ra lỗi, vui lòng thử lại", request
        )
