"""Tác vụ nền của worker (`argus worker`): chuyển cấp quá hạn, ký gốc kiểm toán, lưu giữ/xóa bằng chứng,
phân vùng, relay outbox. Mỗi test chỉ chạm tổ chức riêng của nó (tham số `org_ids`) vì CSDL kiểm thử dùng chung."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from argus_api import worker
from argus_api.db.models import (
    AuditDailyRoot,
    AuditRecord,
    DeletionCertificate,
    Evidence,
    ExamSession,
    Incident,
    Outbox,
)
from sqlalchemy import func, select, update

from tests.integration.helpers import build_exam


async def _incident(
    ctx: SimpleNamespace, org: SimpleNamespace, ex: SimpleNamespace, **kw: Any
) -> uuid.UUID:
    """Chèn trực tiếp một vụ việc bằng tài khoản owner — test nhắm vào worker, không vào luồng Edge."""
    now = datetime.now(UTC)
    fields: dict[str, Any] = {
        "org_id": org.id,
        "session_id": uuid.UUID(ex.session["id"]),
        "room_id": uuid.UUID(ex.room["id"]),
        "family": "DEVICE",
        "behaviors": ["V04_PHONE_USE"],
        "severity": "HIGH",
        "opened_at": now,
        "last_event_at": now,
    }
    fields.update(kw)
    async with ctx.c.db.session(owner=True) as s:
        inc = Incident(**fields)
        s.add(inc)
        await s.flush()
        return inc.id


async def _audit_actions(ctx: SimpleNamespace, org_id: uuid.UUID) -> list[str]:
    async with ctx.c.db.session(owner=True) as s:
        return list(
            (
                await s.scalars(
                    select(AuditRecord.action)
                    .where(AuditRecord.org_id == org_id)
                    .order_by(AuditRecord.seq)
                )
            ).all()
        )


async def test_overdue_open_incident_is_escalated_once(
    ctx: SimpleNamespace, client: httpx.AsyncClient, org: SimpleNamespace
) -> None:
    ex = await build_exam(client, org, candidates=2)
    old = datetime.now(UTC) - timedelta(minutes=10)
    stale = await _incident(ctx, org, ex, opened_at=old, last_event_at=old)
    fresh = await _incident(ctx, org, ex)

    assert await worker.escalate_overdue(ctx.c, org_ids=[org.id]) == 1
    assert await worker.escalate_overdue(ctx.c, org_ids=[org.id]) == 0  # không chuyển cấp lần hai
    async with ctx.c.db.session(owner=True) as s:
        a, b = await s.get(Incident, stale), await s.get(Incident, fresh)
        assert a is not None and a.status == "ESCALATED" and a.escalated_at is not None
        assert b is not None and b.status == "OPEN"  # chưa quá hạn SLA
    assert "incident.auto_escalated" in await _audit_actions(ctx, org.id)


async def test_daily_audit_root_is_signed_once_and_covers_all_records(
    ctx: SimpleNamespace, client: httpx.AsyncClient, org: SimpleNamespace
) -> None:
    await build_exam(client, org, candidates=1)  # sinh nhiều bản ghi kiểm toán trong ngày
    today = datetime.now(UTC).date()
    assert await worker.sign_audit_days(ctx.c, day=today, org_ids=[org.id]) == 1
    assert await worker.sign_audit_days(ctx.c, day=today, org_ids=[org.id]) == 0  # đã ký thì bỏ qua
    async with ctx.c.db.session(owner=True) as s:
        root = await s.scalar(
            select(AuditDailyRoot).where(
                AuditDailyRoot.org_id == org.id, AuditDailyRoot.day == today
            )
        )
        count = await s.scalar(
            select(func.count()).select_from(AuditRecord).where(AuditRecord.org_id == org.id)
        )
    assert root is not None
    assert root.record_count == count and root.first_seq <= root.last_seq
    assert len(root.signature) == 64  # chữ ký Ed25519


async def test_retention_deletes_only_expired_dismissed_evidence_with_certificate(
    ctx: SimpleNamespace, client: httpx.AsyncClient, org: SimpleNamespace
) -> None:
    ex = await build_exam(client, org, candidates=2)
    sid = uuid.UUID(ex.session["id"])
    old = datetime.now(UTC) - timedelta(days=45)  # quá hạn mặc định 30 ngày
    dismissed = await _incident(ctx, org, ex, status="DISMISSED")
    confirmed = await _incident(ctx, org, ex, status="CLOSED", confirmed_at=old)
    keys = {}
    for name, inc in (("dismissed", dismissed), ("confirmed", confirmed)):
        key = f"test/{org.id}/{uuid.uuid4().hex}.jpg"
        await ctx.c.storage.put_bytes(key, b"\xff\xd8gia-lap", "image/jpeg")
        keys[name] = key
        async with ctx.c.db.session(owner=True) as s:
            s.add(
                Evidence(
                    org_id=org.id,
                    session_id=sid,
                    incident_id=inc,
                    kind="frame",
                    storage_key=key,
                    sha256="0" * 64,
                    status="VERIFIED",
                    created_at=old,
                )
            )
    # Chưa niêm phong ca thi ⇒ chưa được xóa gì
    assert await worker.apply_retention(ctx.c, org_ids=[org.id]) == 0
    # Đi đúng máy trạng thái (trigger CSDL chặn nhảy cóc DRAFT → SEALED)
    for status in ("SCHEDULED", "IN_PROGRESS", "ENDED", "SEALED"):
        async with ctx.c.db.session(owner=True) as s:
            await s.execute(update(ExamSession).where(ExamSession.id == sid).values(status=status))
    assert await worker.apply_retention(ctx.c, org_ids=[org.id]) == 1
    assert not await ctx.c.storage.exists(keys["dismissed"])
    assert await ctx.c.storage.exists(keys["confirmed"])  # vụ đã xác nhận giữ 5 năm
    async with ctx.c.db.session(owner=True) as s:
        left = (
            await s.scalars(select(Evidence.storage_key).where(Evidence.org_id == org.id))
        ).all()
        cert = await s.scalar(
            select(DeletionCertificate).where(DeletionCertificate.org_id == org.id)
        )
    assert keys["dismissed"] not in left and keys["confirmed"] in left
    assert cert is not None and cert.items == 1 and len(cert.manifest_sha256) == 64
    assert "retention.deleted" in await _audit_actions(ctx, org.id)


async def test_event_partitions_are_created_idempotently(ctx: SimpleNamespace) -> None:
    await worker.ensure_partitions(ctx.c)
    assert await worker.ensure_partitions(ctx.c) == 0


async def test_outbox_relay_publishes_in_order_and_retries_on_failure(
    ctx: SimpleNamespace, org: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    subject = f"argus.domain.{org.id}.test"
    async with ctx.c.db.session(owner=True) as s:
        rows = [Outbox(org_id=org.id, subject=subject, payload={"n": i}) for i in range(3)]
        s.add_all(rows)
        await s.flush()
        ids = [r.id for r in rows]

    async def down(subject: str, payload: dict[str, Any], msg_id: str) -> bool:
        return False  # NATS mất kết nối

    monkeypatch.setattr(ctx.c.bus, "publish_domain", down)
    await worker.relay_outbox(ctx.c)
    async with ctx.c.db.session(owner=True) as s:
        pending = (await s.scalars(select(Outbox).where(Outbox.id.in_(ids)))).all()
    assert all(r.published_at is None for r in pending)  # không mất, chờ gửi lại

    seen: list[tuple[str, str]] = []

    async def up(subject: str, payload: dict[str, Any], msg_id: str) -> bool:
        seen.append((subject, msg_id))
        return True

    monkeypatch.setattr(ctx.c.bus, "publish_domain", up)
    while await worker.relay_outbox(ctx.c):
        pass
    mine = [m for subj, m in seen if subj == subject]
    assert mine == [f"outbox-{i}" for i in ids]  # đúng thứ tự, msg_id ổn định để NATS khử trùng lặp
    async with ctx.c.db.session(owner=True) as s:
        done = (await s.scalars(select(Outbox).where(Outbox.id.in_(ids)))).all()
    assert all(r.published_at is not None for r in done)
