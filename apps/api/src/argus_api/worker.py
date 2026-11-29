"""Worker nền của Core: relay outbox, chuyển cấp vụ việc quá hạn, partition, ký gốc audit, lưu giữ/xóa.

Chạy:  uv run argus worker
Mọi tác vụ bảo trì dùng tài khoản OWNER (bỏ qua RLS) vì phải xử lý xuyên tổ chức.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from collections.abc import Awaitable, Callable, Collection
from datetime import UTC, date, datetime, timedelta

import structlog
from argus_contracts import PolicyProfile, SessionStatus
from sqlalchemy import Select, select, text

from argus_api.container import Container
from argus_api.db.models import (
    AuditDailyRoot,
    DeletionCertificate,
    Evidence,
    ExamSession,
    Incident,
    Organization,
    RetentionPolicy,
)
from argus_api.modules.admin import DEFAULT_RETENTION
from argus_api.services.bus import rt_subject
from argus_api.services.ingest import incident_payload
from argus_api.services.outbox import relay_once

log = structlog.get_logger(__name__)


async def relay_outbox(c: Container) -> int:
    async with c.db.session(owner=True) as s:
        return await relay_once(s, c.bus)


async def escalate_overdue(c: Container, org_ids: Collection[uuid.UUID] | None = None) -> int:
    """Vụ việc OPEN quá `escalate_after_s` mà chưa ai nhận → chuyển cấp Trưởng điểm (SLA, VI.8).

    `org_ids`: chỉ xử lý các tổ chức này (mặc định: tất cả).
    """
    now = datetime.now(UTC)
    escalated = 0
    async with c.db.session(owner=True) as s:
        rows = (
            await s.execute(
                select(Incident, ExamSession)
                .join(ExamSession, ExamSession.id == Incident.session_id)
                .where(
                    Incident.status == "OPEN",
                    Incident.opened_at < now - timedelta(seconds=30),
                    *([Incident.org_id.in_(list(org_ids))] if org_ids is not None else []),
                )
                .with_for_update(of=Incident, skip_locked=True)
            )
        ).all()
        for inc, sess in rows:
            policy = (
                PolicyProfile.model_validate(sess.policy_snapshot)
                if sess.policy_snapshot
                else PolicyProfile()
            )
            if inc.opened_at > now - timedelta(seconds=policy.escalate_after_s):
                continue
            inc.status, inc.escalated_at = "ESCALATED", now
            await c.audit.append(
                s,
                org_id=inc.org_id,
                actor_type="system",
                actor_id="worker",
                action="incident.auto_escalated",
                target_type="incident",
                target_id=inc.id,
                data={"after_s": policy.escalate_after_s},
            )
            escalated += 1
            msg = {
                "type": "incident.updated",
                "incident": incident_payload(inc),
                "reason": "sla_escalation",
            }
            await c.bus.publish_rt(rt_subject(inc.org_id, "alerts"), msg)
            await c.bus.publish_rt(rt_subject(inc.org_id, "room", inc.room_id), msg)
    return escalated


async def ensure_partitions(c: Container) -> int:
    async with c.db.session(owner=True) as s:
        return int(await s.scalar(text("SELECT argus_ensure_event_partitions(3)")) or 0)


def _orgs(org_ids: Collection[uuid.UUID] | None) -> Select[Organization]:
    q = select(Organization)
    return q.where(Organization.id.in_(list(org_ids))) if org_ids is not None else q


async def sign_audit_days(
    c: Container, day: date | None = None, org_ids: Collection[uuid.UUID] | None = None
) -> int:
    """Ký gốc Merkle nhật ký kiểm toán của một ngày (mặc định: hôm qua) cho các tổ chức chưa ký."""
    yesterday = day or (datetime.now(UTC) - timedelta(days=1)).date()
    signed = 0
    async with c.db.session(owner=True) as s:
        for org in (await s.scalars(_orgs(org_ids))).all():
            exists = await s.scalar(
                select(AuditDailyRoot).where(
                    AuditDailyRoot.org_id == org.id, AuditDailyRoot.day == yesterday
                )
            )
            if exists is None and await c.audit.sign_day(s, org.id, yesterday, c.signer):
                signed += 1
    return signed


async def apply_retention(c: Container, org_ids: Collection[uuid.UUID] | None = None) -> int:
    """Xóa bằng chứng hết hạn lưu giữ (vụ bị bác bỏ, ghi hình liên tục) + chứng nhận xóa (IV.7)."""
    now = datetime.now(UTC)
    removed = 0
    async with c.db.session(owner=True) as s:
        for org in (await s.scalars(_orgs(org_ids))).all():
            policy = {
                **DEFAULT_RETENTION,
                **{
                    r.data_class: r.days
                    for r in (
                        await s.scalars(
                            select(RetentionPolicy).where(RetentionPolicy.org_id == org.id)
                        )
                    ).all()
                },
            }
            cutoff_dismissed = now - timedelta(days=policy["dismissed_evidence"])
            cutoff_video = now - timedelta(days=policy["continuous_video"])
            rows = (
                (
                    await s.execute(
                        select(Evidence)
                        .outerjoin(Incident, Incident.id == Evidence.incident_id)
                        .join(ExamSession, ExamSession.id == Evidence.session_id)
                        .where(
                            Evidence.org_id == org.id,
                            ExamSession.status.in_(
                                [SessionStatus.SEALED.value, SessionStatus.ARCHIVED.value]
                            ),
                            (
                                (
                                    Incident.status.in_(["DISMISSED", "CLOSED"])
                                    & (Incident.confirmed_at.is_(None))
                                    & (Evidence.created_at < cutoff_dismissed)
                                )
                                | (
                                    Evidence.incident_id.is_(None)
                                    & (Evidence.created_at < cutoff_video)
                                )
                            ),
                        )
                    )
                )
                .scalars()
                .all()
            )
            if not rows:
                continue
            manifest = sorted(f"{e.id}:{e.sha256}" for e in rows)
            for e in rows:
                try:
                    await c.storage.delete(e.storage_key)
                except Exception as exc:
                    log.warning("retention_delete_failed", key=e.storage_key, error=str(exc))
                    continue
                await s.delete(e)
                removed += 1
            digest = hashlib.sha256(json.dumps(manifest).encode()).hexdigest()
            s.add(
                DeletionCertificate(
                    org_id=org.id,
                    scope={"policy": policy, "kinds": sorted({e.kind for e in rows})},
                    items=len(rows),
                    manifest_sha256=digest,
                    approved_by="retention-policy",
                    executed_at=now,
                )
            )
            await c.audit.append(
                s,
                org_id=org.id,
                actor_type="system",
                actor_id="worker",
                action="retention.deleted",
                data={"items": len(rows), "manifest_sha256": digest},
            )
    return removed


async def _loop(name: str, every_s: float, fn: Callable[[], Awaitable[int]]) -> None:
    while True:
        try:
            n = await fn()
            if n:
                log.info("worker_task", task=name, count=n)
        except Exception as exc:
            log.warning("worker_task_failed", task=name, error=str(exc))
        await asyncio.sleep(every_s)


async def run_worker(c: Container) -> None:
    await c.start()
    log.info("argus_worker_started")
    try:
        await asyncio.gather(
            _loop("outbox", 1.0, lambda: relay_outbox(c)),
            _loop("escalation", 10.0, lambda: escalate_overdue(c)),
            _loop("partitions", 3600.0, lambda: ensure_partitions(c)),
            _loop("audit_roots", 3600.0, lambda: sign_audit_days(c)),
            _loop("retention", 6 * 3600.0, lambda: apply_retention(c)),
        )
    finally:
        await c.stop()
