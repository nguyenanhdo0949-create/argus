"""Transactional outbox: ghi sự kiện miền trong CÙNG giao dịch với thay đổi nghiệp vụ.

Relay (chạy trong worker) đọc các dòng chưa phát, đẩy sang NATS JetStream với Nats-Msg-Id = id
dòng outbox → JetStream tự khử trùng nếu relay gửi lại (at-least-once + idempotent = exactly-once
về mặt hiệu ứng).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

import structlog
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from argus_api.db.models import Outbox
from argus_api.services.bus import Bus

log = structlog.get_logger(__name__)


def enqueue(
    session: AsyncSession, org_id: uuid.UUID | None, event_type: str, payload: dict[str, Any]
) -> None:
    session.add(
        Outbox(
            org_id=org_id,
            subject=f"argus.domain.{org_id or 'platform'}.{event_type}",
            payload={"type": event_type, "at": datetime.now(UTC).isoformat(), **payload},
        )
    )


async def relay_once(session: AsyncSession, bus: Bus, batch: int = 200) -> int:
    """Phát một lô outbox; trả về số dòng đã phát. Gọi trong giao dịch của tài khoản owner."""
    rows = (
        await session.scalars(
            select(Outbox)
            .where(Outbox.published_at.is_(None))
            .order_by(Outbox.id)
            .limit(batch)
            .with_for_update(skip_locked=True)
        )
    ).all()
    sent: list[int] = []
    for row in rows:
        try:
            ok = await bus.publish_domain(row.subject, row.payload, msg_id=f"outbox-{row.id}")
        except Exception as exc:
            log.warning("outbox_publish_failed", id=row.id, error=str(exc))
            ok = False
        if not ok:
            await session.execute(
                update(Outbox).where(Outbox.id == row.id).values(attempts=Outbox.attempts + 1)
            )
            break
        sent.append(row.id)
    if sent:
        await session.execute(
            update(Outbox).where(Outbox.id.in_(sent)).values(published_at=datetime.now(UTC))
        )
    return len(sent)
