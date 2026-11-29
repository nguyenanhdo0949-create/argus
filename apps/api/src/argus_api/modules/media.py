"""Xem trực tiếp: token WebRTC ngắn hạn theo phòng + callback xác thực của MediaMTX (ADR-006, VII.1).

Khắc phục S1 của v1 (camera xem được không cần đăng nhập): MediaMTX hỏi Core cho MỌI yêu cầu đọc/ghi.
- read  : cần token media (JWT 2 phút) có path trong danh sách — chỉ cấp khi qua ABAC phòng/khung giờ.
- publish: Edge dùng khóa thiết bị; điện thoại/trình duyệt dùng token publish cấp riêng cho path đó.
"""

from __future__ import annotations

import hmac
import uuid
from typing import Any
from urllib.parse import parse_qs

from argus_contracts.base import ApiModel
from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select

from argus_api.container import Container
from argus_api.db.models import Device, EdgeNode, Room
from argus_api.deps import get_container, require
from argus_api.errors import Unauthorized
from argus_api.modules.common import audit, found, utcnow
from argus_api.security.authz import Perm, Principal
from argus_api.security.tokens import hash_token
from argus_api.services.access import require_room

router = APIRouter(prefix="/api/v1", tags=["Xem trực tiếp"])


class LiveTokenOut(ApiModel):
    token: str
    expires_in: int
    streams: list[dict[str, Any]]


@router.get("/live/{room_id}/token", response_model=LiveTokenOut)
async def live_token(
    room_id: uuid.UUID,
    p: Principal = Depends(require(Perm.LIVE_VIEW)),
    c: Container = Depends(get_container),
) -> LiveTokenOut:
    async with c.db.session(p.org_id) as s:
        room = found(await s.get(Room, room_id), "Phòng")
        await require_room(s, p, Perm.LIVE_VIEW, room_id, utcnow())
        cams = (
            await s.scalars(
                select(Device).where(Device.room_id == room_id, Device.kind == "camera")
            )
        ).all()
        paths = [d.stream_path for d in cams if d.stream_path]
        token = c.tokens.issue_media(
            user_id=p.user_id or uuid.UUID(int=0), org_id=p.org_id, paths=paths, action="read"
        )
        await audit(c, s, p, "live.viewed", "room", room_id, {"paths": paths})
        base = c.settings.media_whep_base.rstrip("/")
        return LiveTokenOut(
            token=token,
            expires_in=c.settings.media_token_ttl_s,
            streams=[
                {
                    "camera_id": str(d.id),
                    "name": d.name,
                    "role": d.role,
                    "path": d.stream_path,
                    "whep_url": f"{base}/{d.stream_path}/whep",
                    "status": d.status,
                }
                for d in cams
                if d.stream_path
            ],
        )
        _ = room


@router.post("/devices/{device_id}/publish-token")
async def publish_token(
    device_id: uuid.UUID,
    p: Principal = Depends(require(Perm.DEVICE_MANAGE)),
    c: Container = Depends(get_container),
) -> dict[str, Any]:
    """Token cho điện thoại/trình duyệt đẩy luồng (WHIP) vào đúng path của thiết bị — dùng ở trang /capture."""
    async with c.db.session(p.org_id) as s:
        dev = found(await s.get(Device, device_id), "Thiết bị")
        token = c.tokens.issue_media(
            user_id=p.user_id or uuid.UUID(int=0),
            org_id=p.org_id,
            paths=[dev.stream_path or ""],
            action="publish",
        )
        await audit(c, s, p, "media.publish_token_issued", "device", device_id)
        base = c.settings.media_whep_base.rstrip("/")
        return {
            "token": token,
            "whip_url": f"{base}/{dev.stream_path}/whip",
            "expires_in": c.settings.media_token_ttl_s,
        }


@router.post("/media/auth", include_in_schema=False)
async def mediamtx_auth(request: Request, c: Container = Depends(get_container)) -> Response:
    """Callback của MediaMTX: 200 = cho phép, 401 = từ chối. Không lộ lý do ra ngoài."""
    secret = c.settings.media_hook_secret
    if secret is not None and not hmac.compare_digest(
        request.query_params.get("k", "").encode(), secret.get_secret_value().encode()
    ):
        return Response(
            status_code=401
        )  # chỉ MediaMTX biết bí mật ⇒ hook không thành "máy thử khóa"
    body: dict[str, Any] = await request.json()
    action, path = body.get("action", ""), str(body.get("path", "")).strip("/")
    token = body.get("token") or ""
    if not token:
        qs = parse_qs(body.get("query") or "")
        token = (qs.get("token") or qs.get("jwt") or [""])[0]
    try:
        if action in ("read", "playback"):
            claims = c.tokens.decode(token, "media")
            if claims.get("act") == "read" and path in claims.get("paths", []):
                return Response(status_code=200)
        elif action == "publish":
            user, password = body.get("user") or "", body.get("password") or ""
            if user == "edge" and password.startswith("edge_"):
                async with c.db.session(owner=True) as s:
                    node = await s.scalar(
                        select(EdgeNode).where(
                            EdgeNode.api_key_hash == hash_token(password),
                            EdgeNode.status == "ACTIVE",
                        )
                    )
                    if node is not None:
                        dev = await s.scalar(
                            select(Device).where(
                                Device.stream_path == path, Device.org_id == node.org_id
                            )
                        )
                        if dev is not None:
                            return Response(status_code=200)
            elif token:
                claims = c.tokens.decode(token, "media")
                if claims.get("act") == "publish" and path in claims.get("paths", []):
                    return Response(status_code=200)
    except Unauthorized:
        pass
    return Response(status_code=401)
