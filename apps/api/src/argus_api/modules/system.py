"""Health/readiness, phiên bản, metrics Prometheus (Phần XI)."""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from sqlalchemy import text

from argus_api.container import Container
from argus_api.deps import get_container

router = APIRouter(tags=["Hệ thống"])

REQUESTS = Counter("argus_http_requests_total", "Số request HTTP", ["method", "route", "status"])
LATENCY = Histogram(
    "argus_http_request_seconds",
    "Độ trễ request HTTP",
    ["method", "route"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.2, 0.4, 0.8, 1.6, 3.2),
)


def observe(request: Request, status: int, started: float) -> None:
    route = request.scope.get("route")
    path = getattr(route, "path", "unmatched")
    REQUESTS.labels(request.method, path, str(status)).inc()
    LATENCY.labels(request.method, path).observe(time.perf_counter() - started)


@router.get("/healthz", include_in_schema=False)
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/readyz", include_in_schema=False)
async def readyz(response: Response, c: Container = Depends(get_container)) -> dict[str, Any]:
    checks: dict[str, Any] = {}
    try:
        async with c.db.app_engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as exc:
        checks["database"] = f"error: {type(exc).__name__}"
    checks["nats"] = "ok" if c.bus.connected else "degraded"
    checks["storage"] = "ok" if c.storage.available else "degraded"
    checks["face_models"] = "ok" if c.face.available else "missing"
    ready = checks["database"] == "ok"
    response.status_code = 200 if ready else 503
    return {"ready": ready, "checks": checks}


@router.get("/api/v1/version")
async def version(c: Container = Depends(get_container)) -> dict[str, str]:
    return {"name": c.settings.app_name, "version": c.settings.version, "env": c.settings.env}


@router.get("/metrics", include_in_schema=False)
async def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
