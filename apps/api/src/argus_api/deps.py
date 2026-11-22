"""Phụ thuộc FastAPI: lấy bộ chứa dịch vụ, xác thực người dùng/thiết bị, kiểm tra quyền."""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from fastapi import Depends, Request
from sqlalchemy import select

from argus_api.container import Container
from argus_api.db.models import EdgeNode
from argus_api.errors import Forbidden, Unauthorized
from argus_api.security.authz import Grant, Perm, Principal
from argus_api.security.tokens import hash_token


def get_container(request: Request) -> Container:
    container: Container = request.app.state.container
    return container


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _bearer(request: Request) -> str:
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise Unauthorized("Thiếu token xác thực")
    return token.strip()


async def current_user(request: Request, c: Container = Depends(get_container)) -> Principal:
    claims = c.tokens.decode(_bearer(request), "access")
    principal = Principal(
        kind="user",
        org_id=uuid.UUID(claims["org"]),
        user_id=uuid.UUID(claims["sub"]),
        username=claims.get("usr", ""),
        grants=tuple(Grant.from_claim(g) for g in claims.get("grants", [])),
        mfa="otp" in claims.get("amr", []),
        ip=client_ip(request),
        family_id=uuid.UUID(claims["fam"]) if claims.get("fam") else None,
    )
    request.state.principal = principal
    return principal


def require(*perms: Perm) -> Callable[..., Awaitable[Principal]]:
    """Dependency: người dùng phải có ĐỦ các quyền RBAC liệt kê."""

    async def _dep(principal: Principal = Depends(current_user)) -> Principal:
        missing = [p.value for p in perms if not principal.has(p)]
        if missing:
            raise Forbidden(f"Thiếu quyền: {', '.join(missing)}")
        return principal

    return _dep


async def current_edge(request: Request, c: Container = Depends(get_container)) -> Principal:
    """Xác thực thiết bị biên bằng khóa API (P6 bổ sung mTLS)."""
    key = request.headers.get("x-edge-key") or ""
    if not key.startswith("edge_"):
        raise Unauthorized("Thiếu khóa thiết bị biên")
    async with c.db.session(owner=True) as s:
        node = await s.scalar(select(EdgeNode).where(EdgeNode.api_key_hash == hash_token(key)))
        if node is None or node.status != "ACTIVE":
            raise Unauthorized("Khóa thiết bị không hợp lệ hoặc đã bị thu hồi")
        node.last_heartbeat_at = datetime.now(UTC)
        principal = Principal(
            kind="edge",
            org_id=node.org_id,
            edge_node_id=node.id,
            username=node.name,
            ip=client_ip(request),
        )
    request.state.principal = principal
    return principal
