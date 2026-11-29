"""Phụ thuộc FastAPI: lấy bộ chứa dịch vụ, xác thực người dùng/thiết bị, kiểm tra quyền."""

from __future__ import annotations

import hmac
import re
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from fastapi import Depends, Request
from sqlalchemy import select

from argus_api.container import Container
from argus_api.db.models import EdgeNode
from argus_api.errors import Forbidden, Unauthorized
from argus_api.security.authz import Grant, Perm, Principal
from argus_api.security.edge_ca import normalize_fingerprint
from argus_api.security.proxy import PEER_KEY, trusted_networks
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


#: Khi phiên bị hạn chế (mật khẩu tạm / chưa bật MFA bắt buộc) chỉ được gọi các API tự khắc phục
RESTRICTED_ALLOWED = frozenset(
    {
        "/api/v1/auth/me",
        "/api/v1/auth/password",
        "/api/v1/auth/mfa/setup",
        "/api/v1/auth/mfa/enable",
        "/api/v1/auth/logout",
    }
)
RESTRICTION_TEXT = {
    "pwd": "đổi mật khẩu tạm",
    "mfa": "bật xác thực hai lớp (bắt buộc với vai trò của bạn)",
}


async def current_user(request: Request, c: Container = Depends(get_container)) -> Principal:
    claims = c.tokens.decode(_bearer(request), "access")
    restrictions = tuple(str(r) for r in claims.get("rst", []))
    if restrictions and request.url.path not in RESTRICTED_ALLOWED:
        # Chặn phía máy chủ — không phụ thuộc giao diện có chuyển hướng hay không
        need = " và ".join(RESTRICTION_TEXT.get(r, r) for r in restrictions)
        raise Forbidden(f"Phiên đang bị hạn chế: cần {need} trước khi dùng hệ thống")
    principal = Principal(
        kind="user",
        org_id=uuid.UUID(claims["org"]),
        user_id=uuid.UUID(claims["sub"]),
        username=claims.get("usr", ""),
        grants=tuple(Grant.from_claim(g) for g in claims.get("grants", [])),
        mfa="otp" in claims.get("amr", []),
        ip=client_ip(request),
        family_id=uuid.UUID(claims["fam"]) if claims.get("fam") else None,
        restrictions=restrictions,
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


_SHA256_HEX = re.compile(r"[0-9a-f]{64}")


def client_cert_fingerprint(request: Request, c: Container) -> str | None:
    """Dấu vân tay chứng chỉ client do reverse proxy (đã xác minh mTLS) chuyển tới.

    Chỉ tin header khi kết nối đến từ proxy khai báo trong `trusted_proxies` — máy khách gửi thẳng
    header giả sẽ bị bỏ qua.
    """
    value = request.headers.get(c.settings.mtls_fingerprint_header)
    # IP kết nối TCP TRỰC TIẾP (TrustedProxyMiddleware lưu lại) — không phải IP Edge gốc trong X-Forwarded-For
    peer = request.scope.get(PEER_KEY, client_ip(request))
    if not value or peer not in trusted_networks(tuple(c.settings.trusted_proxies)):
        return None
    fp = normalize_fingerprint(value)
    # Proxy không có chứng chỉ client có thể chuyển nguyên placeholder (vd Caddy để lại
    # "{http.request.tls.client.fingerprint}") ⇒ coi như KHÔNG có chứng chỉ, không phải chứng chỉ lạ.
    return fp if _SHA256_HEX.fullmatch(fp) else None


async def current_edge(request: Request, c: Container = Depends(get_container)) -> Principal:
    """Xác thực thiết bị biên: khóa API + (tùy chế độ) chứng chỉ client mTLS khớp bản ghi Edge."""
    key = request.headers.get("x-edge-key") or ""
    if not key.startswith("edge_"):
        raise Unauthorized("Thiếu khóa thiết bị biên")
    fp = client_cert_fingerprint(request, c)
    if c.settings.edge_mtls == "required" and fp is None:
        raise Unauthorized("Thiếu chứng chỉ client (mTLS) — Edge phải kết nối qua cổng mTLS")
    async with c.db.session(owner=True) as s:
        node = await s.scalar(select(EdgeNode).where(EdgeNode.api_key_hash == hash_token(key)))
        if node is None or node.status != "ACTIVE":
            raise Unauthorized("Khóa thiết bị không hợp lệ hoặc đã bị thu hồi")
        if (
            c.settings.edge_mtls != "off"
            and fp is not None
            and (
                node.cert_fingerprint is None or not hmac.compare_digest(fp, node.cert_fingerprint)
            )
        ):
            raise Unauthorized("Chứng chỉ client không thuộc thiết bị này")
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
