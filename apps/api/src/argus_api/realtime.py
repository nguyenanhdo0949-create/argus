"""Cổng realtime WebSocket (Phần III.7) — có xác thực, kiểm tra ABAC từng kênh, chống nghẽn.

Giao thức:
  client → {"type": "auth", "token": "<access token>"}                 (bắt buộc, trong 5 giây)
  client → {"type": "subscribe", "channel": "room:<id>" | "session:<id>" | "alerts"}
  server → {"type": "event", "channel": ..., "data": {...}} | {"type": "error", ...} | {"type": "ping"}
Khắc phục S5 của v1 (Socket.IO không xác thực, phát cho mọi client).
"""

from __future__ import annotations

import asyncio
import contextlib
import uuid
from collections.abc import Awaitable, Callable, Coroutine
from typing import Any

import structlog
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from argus_api.container import Container
from argus_api.errors import AppError
from argus_api.modules.common import utcnow
from argus_api.security.authz import Grant, Perm, Principal
from argus_api.services.access import accessible_rooms
from argus_api.services.bus import rt_subject

log = structlog.get_logger(__name__)
router = APIRouter()
QUEUE_MAX = 500


@router.websocket("/api/v1/ws")
async def ws_endpoint(ws: WebSocket) -> None:
    c: Container = ws.app.state.container
    await ws.accept()
    try:
        first = await asyncio.wait_for(ws.receive_json(), timeout=5)
        claims = (
            c.tokens.decode(str(first.get("token", "")), "access")
            if first.get("type") == "auth"
            else None
        )
    except (TimeoutError, AppError, ValueError):
        claims = None
    if claims and claims.get("rst"):
        claims = None  # phiên bị hạn chế (mật khẩu tạm/chưa bật MFA bắt buộc) không được nhận dữ liệu thời gian thực
    if not claims:
        await ws.send_json({"type": "error", "error": "unauthorized"})
        await ws.close(code=4401)
        return
    p = Principal(
        kind="user",
        org_id=uuid.UUID(claims["org"]),
        user_id=uuid.UUID(claims["sub"]),
        username=claims.get("usr", ""),
        grants=tuple(Grant.from_claim(g) for g in claims.get("grants", [])),
    )
    queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=QUEUE_MAX)
    unsubs: dict[str, Callable[[], Awaitable[None]]] = {}
    allowed_cache: dict[str, Any] = {"rooms": None, "at": 0.0}

    async def rooms_allowed() -> set[uuid.UUID] | None:
        now = asyncio.get_running_loop().time()
        if now - allowed_cache["at"] > 60:  # làm mới quyền theo khung giờ mỗi phút
            async with c.db.session(p.org_id) as s:
                allowed_cache["rooms"] = await accessible_rooms(s, p, Perm.ALERT_HANDLE, utcnow())
            allowed_cache["at"] = now
        return allowed_cache["rooms"]  # type: ignore[no-any-return]

    def make_handler(
        channel: str, filter_rooms: bool
    ) -> Callable[[str, dict[str, Any]], Coroutine[Any, Any, None]]:
        async def _handle(_subject: str, payload: dict[str, Any]) -> None:
            if filter_rooms:
                allowed = await rooms_allowed()
                room = (payload.get("incident") or {}).get("room_id")
                if allowed is not None and (room is None or uuid.UUID(room) not in allowed):
                    return
            if queue.full():  # back-pressure: bỏ thông điệp cũ nhất thay vì treo bộ nhớ
                with contextlib.suppress(asyncio.QueueEmpty):
                    queue.get_nowait()
            queue.put_nowait({"type": "event", "channel": channel, "data": payload})

        return _handle

    async def sender() -> None:
        while True:
            try:
                item = await asyncio.wait_for(queue.get(), timeout=25)
            except TimeoutError:
                item = {"type": "ping"}
            await ws.send_json(item)

    send_task = asyncio.create_task(sender())
    await ws.send_json({"type": "ready", "user": p.username})
    try:
        while True:
            msg = await ws.receive_json()
            kind, channel = msg.get("type"), str(msg.get("channel", ""))
            if kind == "subscribe" and channel not in unsubs:
                try:
                    subject, filter_rooms = await _authorize(c, p, channel, rooms_allowed)
                except PermissionError as exc:
                    await ws.send_json({"type": "error", "channel": channel, "error": str(exc)})
                    continue
                unsubs[channel] = await c.bus.subscribe(
                    subject, make_handler(channel, filter_rooms)
                )
                await ws.send_json({"type": "subscribed", "channel": channel})
            elif kind == "unsubscribe" and channel in unsubs:
                await unsubs.pop(channel)()
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        send_task.cancel()
        for unsub in unsubs.values():
            await unsub()


async def _authorize(
    c: Container,
    p: Principal,
    channel: str,
    rooms_allowed: Callable[[], Awaitable[set[uuid.UUID] | None]],
) -> tuple[str, bool]:
    if channel == "alerts":
        if not p.has(Perm.ALERT_HANDLE) and not p.has(Perm.INCIDENT_READ):
            raise PermissionError("forbidden")
        return rt_subject(p.org_id, "alerts"), not p.org_wide(Perm.INCIDENT_READ)
    prefix, _, ident = channel.partition(":")
    try:
        target = uuid.UUID(ident)
    except ValueError as exc:
        raise PermissionError("bad_channel") from exc
    if prefix == "room":
        allowed = await rooms_allowed()
        if not p.has(Perm.LIVE_VIEW) and not p.has(Perm.INCIDENT_READ):
            raise PermissionError("forbidden")
        if allowed is not None and target not in allowed:
            raise PermissionError("forbidden")
        return rt_subject(p.org_id, "room", target), False
    if prefix == "session":
        if not p.has(Perm.EXAM_READ):
            raise PermissionError("forbidden")
        return rt_subject(p.org_id, "session", target), not p.org_wide(Perm.INCIDENT_READ)
    if prefix == "edge" and p.has(Perm.DEVICE_MANAGE):
        return rt_subject(p.org_id, "edge", target), False
    raise PermissionError("bad_channel")
