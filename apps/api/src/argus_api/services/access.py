"""Kiểm soát truy cập theo ngữ cảnh (ABAC) — quyền gắn với lịch coi thi thật (Phần VII.2).

cho_phép(user, "live.view", room) ⇔ ∃ phân công p: p.user = user ∧ p.room = room
                                     ∧ now ∈ [p.bắt_đầu − 30 phút, p.kết_thúc + 15 phút]
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from argus_api.db.models import ProctorAssignment, Room, RoomAllocation
from argus_api.errors import Forbidden
from argus_api.security.authz import Perm, Principal


async def accessible_rooms(
    session: AsyncSession,
    principal: Principal,
    perm: Perm,
    now: datetime,
    before_min: int = 30,
    after_min: int = 15,
) -> set[uuid.UUID] | None:
    """Tập phòng được phép; None nghĩa là toàn bộ phòng của tổ chức."""
    if not principal.has(perm):
        return set()
    if principal.org_wide(perm):
        return None
    rooms: set[uuid.UUID] = set()
    sites = principal.site_scopes(perm)
    if sites:
        rows = await session.scalars(select(Room.id).where(Room.site_id.in_(sites)))
        rooms.update(rows.all())
    if principal.user_id is not None:
        # now ∈ [L − before, U + after]  ⇔  L ≤ now + before  ∧  U ≥ now − after
        lo = now + timedelta(minutes=before_min)
        hi = now - timedelta(minutes=after_min)
        rows = await session.scalars(
            select(RoomAllocation.room_id)
            .join(ProctorAssignment, ProctorAssignment.room_allocation_id == RoomAllocation.id)
            .where(
                and_(
                    ProctorAssignment.user_id == principal.user_id,
                    ProctorAssignment.status == "ACTIVE",
                    func.lower(ProctorAssignment.time_window) <= lo,
                    func.upper(ProctorAssignment.time_window) >= hi,
                )
            )
        )
        rooms.update(rows.all())
    return rooms


async def require_room(
    session: AsyncSession, principal: Principal, perm: Perm, room_id: uuid.UUID, now: datetime
) -> None:
    allowed = await accessible_rooms(session, principal, perm, now)
    if allowed is not None and room_id not in allowed:
        raise Forbidden("Bạn không được phân công phòng này trong khung giờ hiện tại")
