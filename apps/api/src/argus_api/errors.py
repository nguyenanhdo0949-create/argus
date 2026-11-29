"""Lỗi theo chuẩn RFC 9457 (Problem Details) — không bao giờ lộ stack trace (khắc phục S10)."""

from __future__ import annotations

from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError, DBAPIError, IntegrityError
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


def _sqlstate(exc: DBAPIError) -> str:
    """Mã SQLSTATE của lỗi gốc (asyncpg đặt ở lỗi gốc hoặc nguyên nhân của bộ chuyển đổi DB-API)."""
    for err in (exc.orig, getattr(exc.orig, "__cause__", None)):
        state = getattr(err, "sqlstate", None) or getattr(err, "pgcode", None)
        if isinstance(state, str):
            return state
    return ""


def problem_response(
    status: int, code: str, title: str, detail: str, request: Request, **extra: Any
) -> JSONResponse:
    """Phản hồi lỗi RFC 9457 dùng được cả ngoài exception handler (ví dụ trong middleware)."""
    return _problem(status, code, title, detail, request, **extra)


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

    # Lưới an toàn: lỗi CSDL do dữ liệu đầu vào (tham chiếu không tồn tại, vượt miền giá trị, ký tự không lưu được)
    # là lỗi phía client, không phải 500. Phân loại theo SQLSTATE vì driver asyncpg chỉ được SQLAlchemy gói thành
    # DBAPIError chung cho nhiều lỗi dữ liệu (phát hiện bằng fuzz Schemathesis). Mã nghiệp vụ vẫn nên kiểm tra
    # trước và trả 404/422 rõ nghĩa hơn — handler chỉ đỡ chỗ sót.
    @app.exception_handler(DBAPIError)
    async def _db_error(request: Request, exc: DBAPIError) -> JSONResponse:
        state = _sqlstate(exc)
        if isinstance(exc, IntegrityError) or state.startswith("23"):
            log.warning("db_integrity_error", path=request.url.path, sqlstate=state)
            return _problem(
                409,
                "integrity_conflict",
                "Xung đột dữ liệu",
                "Dữ liệu tham chiếu không tồn tại hoặc vi phạm ràng buộc",
                request,
            )
        if isinstance(exc, DataError) or state.startswith("22"):
            log.warning("db_data_error", path=request.url.path, sqlstate=state)
            return _problem(
                422,
                "invalid_value",
                "Giá trị không hợp lệ",
                "Giá trị nằm ngoài miền cho phép",
                request,
            )
        return await _unhandled(request, exc)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled_error", path=request.url.path)
        return _problem(
            500, "internal_error", "Lỗi hệ thống", "Đã xảy ra lỗi, vui lòng thử lại", request
        )

    _document_problem_responses(app)


PROBLEM_SCHEMA: dict[str, Any] = {
    "title": "Problem",
    "description": "Lỗi theo RFC 9457 (Problem Details). `errors` chỉ có ở lỗi kiểm tra dữ liệu (422).",
    "type": "object",
    "required": ["type", "title", "status", "detail", "instance"],
    "properties": {
        "type": {"type": "string"},
        "title": {"type": "string"},
        "status": {"type": "integer"},
        "detail": {"type": "string"},
        "instance": {"type": "string"},
        "request_id": {"type": ["string", "null"]},
        "errors": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["loc", "msg", "type"],
                "properties": {
                    "loc": {"type": "array", "items": {"type": ["string", "integer"]}},
                    "msg": {"type": "string"},
                    "type": {"type": "string"},
                },
            },
        },
    },
    "additionalProperties": True,  # AppError(extra=...) có thể thêm trường ngữ cảnh
}


def _document_problem_responses(app: FastAPI) -> None:
    """Đặc tả OpenAPI khai báo đúng định dạng lỗi thật: `application/problem+json` theo lược đồ `Problem`.

    FastAPI mặc định khai báo 422 là `application/json` với lược đồ HTTPValidationError — không khớp phản hồi thật
    (phát hiện bằng kiểm thử hợp đồng Schemathesis). Mỗi thao tác: 422 và `default` (mọi mã lỗi khác) → Problem.
    """
    build = app.openapi

    def openapi() -> dict[str, Any]:
        if app.openapi_schema is not None:
            return app.openapi_schema
        schema = build()
        problem = {"application/problem+json": {"schema": {"$ref": "#/components/schemas/Problem"}}}
        for path_item in schema.get("paths", {}).values():
            for op in path_item.values():
                responses = op.get("responses") if isinstance(op, dict) else None
                if responses is None:
                    continue
                if "422" in responses:
                    responses["422"] = {"description": "Dữ liệu không hợp lệ", "content": problem}
                responses.setdefault(
                    "default", {"description": "Lỗi (RFC 9457 Problem Details)", "content": problem}
                )
        components = schema.setdefault("components", {}).setdefault("schemas", {})
        components.pop("HTTPValidationError", None)
        components.pop("ValidationError", None)
        components["Problem"] = PROBLEM_SCHEMA
        return schema

    app.openapi = openapi  # type: ignore[method-assign]
