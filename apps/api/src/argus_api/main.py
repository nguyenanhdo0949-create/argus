"""Điểm khởi tạo ứng dụng Core (FastAPI)."""

from __future__ import annotations

import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from urllib.parse import unquote_plus

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from argus_api.container import Container
from argus_api.errors import install_error_handlers, problem_response
from argus_api.logging import configure_logging
from argus_api.modules import (
    admin,
    analytics,
    audit_api,
    auth,
    candidates,
    checkin,
    edge,
    evidence,
    exam_client,
    exams,
    incidents,
    media,
    org,
    privacy,
    system,
    telemetry,
)
from argus_api.realtime import router as realtime_router
from argus_api.security.proxy import TrustedProxyMiddleware
from argus_api.settings import Settings, get_settings

log = structlog.get_logger(__name__)

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}
API_CSP = "default-src 'none'; frame-ancestors 'none'"


async def _check_pool_budget(c: Container) -> None:
    """Cảnh báo khi tổng pool của mọi worker có thể vượt max_connections của PostgreSQL (lỗi 500 khi quá tải)."""
    from sqlalchemy import text

    from argus_api.db.session import pool_budget

    try:
        async with c.db.session(owner=True) as s:
            max_conn = int(await s.scalar(text("SHOW max_connections")) or 0)
    except Exception:  # không chặn khởi động vì phép kiểm tra phụ
        log.warning("db_pool_budget_unchecked")
        return
    ok, need, best = pool_budget(c.settings.workers, c.settings.db_pool_size, max_conn)
    if not ok:
        log.warning(
            "db_pool_oversubscribed",
            workers=c.settings.workers,
            pool_size=c.settings.db_pool_size,
            max_connections_needed=need,
            postgres_max_connections=max_conn,
            recommended_pool_size=best,
            hint="Đặt ARGUS_DB_POOL_SIZE theo khuyến nghị, tăng max_connections, hoặc dùng PgBouncer",
        )


_NUL = chr(0)


def create_app(settings: Settings | None = None, container: Container | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.env)
    c = container or Container.build(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        await c.start()
        await _check_pool_budget(c)
        log.info(
            "argus_core_started",
            env=settings.env,
            version=settings.version,
            face_models=c.face.available,
        )
        yield
        await c.stop()

    app = FastAPI(
        title="ARGUS — Exam Integrity Platform API",
        version=settings.version,
        description="Nền tảng liêm chính thi cử đa lớp. Tài liệu: docs/KE_HOACH_NANG_CAP.md",
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    app.state.container = c
    install_error_handlers(app)

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex
        request.state.request_id = rid
        structlog.contextvars.bind_contextvars(request_id=rid)
        started = time.perf_counter()
        response: Response
        try:
            if _NUL in unquote_plus(request.url.path) or _NUL in unquote_plus(request.url.query):
                # %00 trong đường dẫn/tham số: PostgreSQL không lưu được NUL ⇒ từ chối sớm (fuzz Schemathesis)
                response = problem_response(
                    422,
                    "invalid_value",
                    "Giá trị không hợp lệ",
                    "Đường dẫn hoặc tham số chứa ký tự NUL",
                    request,
                )
            else:
                response = await call_next(request)
        finally:
            structlog.contextvars.unbind_contextvars("request_id")
        response.headers["X-Request-ID"] = rid
        for k, v in SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)
        if not request.url.path.startswith("/api/docs"):
            response.headers.setdefault("Content-Security-Policy", API_CSP)
        if settings.cookie_secure:
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=63072000; includeSubDomains"
            )
        if request.url.path.startswith("/api/") and "cache-control" not in response.headers:
            response.headers["Cache-Control"] = "no-store"
        system.observe(request, response.status_code, started)
        return response

    app.add_middleware(GZipMiddleware, minimum_size=2048)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID", "X-Edge-Key"],
    )
    # Thêm sau cùng ⇒ ngoài cùng: mọi middleware/route thấy IP máy khách thật (khi sau proxy tin cậy)
    app.add_middleware(TrustedProxyMiddleware, trusted=settings.trusted_proxies)
    for module in (
        system,
        auth,
        admin,
        org,
        candidates,
        exams,
        checkin,
        edge,
        incidents,
        evidence,
        analytics,
        audit_api,
        media,
        telemetry,
        exam_client,
        privacy,
    ):
        app.include_router(module.router)
    app.include_router(realtime_router)
    return app


def app_factory() -> FastAPI:
    return create_app()
