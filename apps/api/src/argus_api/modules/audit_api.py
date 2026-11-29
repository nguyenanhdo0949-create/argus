"""Nhật ký kiểm toán: xem, xác minh toàn vẹn chuỗi băm, khóa công khai, gốc ký hằng ngày (IV.5)."""

from __future__ import annotations

import base64
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select

from argus_api.container import Container
from argus_api.db.models import AuditDailyRoot, AuditRecord
from argus_api.deps import get_container, require
from argus_api.security.authz import Perm, Principal

router = APIRouter(prefix="/api/v1/audit", tags=["Kiểm toán"])


@router.get("")
async def list_audit(
    action: str | None = Query(default=None, max_length=64),
    actor_id: str | None = Query(default=None, max_length=64),
    target_id: str | None = Query(default=None, max_length=64),
    before_seq: int | None = Query(default=None, ge=1, le=2**63 - 1),  # seq là BIGINT
    limit: int = Query(100, ge=1, le=1000),
    p: Principal = Depends(require(Perm.AUDIT_READ)),
    c: Container = Depends(get_container),
) -> list[dict[str, Any]]:
    async with c.db.session(p.org_id) as s:
        q = select(AuditRecord).where(AuditRecord.org_id == p.org_id)
        if action:
            q = q.where(AuditRecord.action.like(f"{action}%"))
        if actor_id:
            q = q.where(AuditRecord.actor_id == actor_id)
        if target_id:
            q = q.where(AuditRecord.target_id == target_id)
        if before_seq:
            q = q.where(AuditRecord.seq < before_seq)
        rows = (await s.scalars(q.order_by(AuditRecord.seq.desc()).limit(limit))).all()
        return [
            {
                "seq": r.seq,
                "at": r.at,
                "actor_type": r.actor_type,
                "actor_id": r.actor_id,
                "action": r.action,
                "target_type": r.target_type,
                "target_id": r.target_id,
                "data": r.data,
                "ip": r.ip,
                "hash": bytes(r.hash).hex(),
            }
            for r in rows
        ]


@router.get("/verify")
async def verify_chain(
    p: Principal = Depends(require(Perm.AUDIT_VERIFY)), c: Container = Depends(get_container)
) -> dict[str, Any]:
    async with c.db.session(p.org_id) as s:
        res = await c.audit.verify(s, p.org_id)
        roots = (
            await s.scalars(
                select(AuditDailyRoot)
                .where(AuditDailyRoot.org_id == p.org_id)
                .order_by(AuditDailyRoot.day.desc())
                .limit(30)
            )
        ).all()
        await c.audit.append(
            s,
            org_id=p.org_id,
            actor_type="user",
            actor_id=p.actor_id,
            action="audit.verified",
            data={"ok": res.ok, "count": res.count},
            ip=p.ip,
        )
        return {
            "ok": res.ok,
            "records": res.count,
            "last_seq": res.last_seq,
            "first_bad_seq": res.first_bad_seq,
            "reason": res.reason,
            "daily_roots": [
                {
                    "day": r.day.isoformat(),
                    "merkle_root": bytes(r.merkle_root).hex(),
                    "records": r.record_count,
                    "key_id": r.key_id,
                    "signature_b64": base64.b64encode(bytes(r.signature)).decode(),
                }
                for r in roots
            ],
        }


@router.get("/public-key")
async def public_key(c: Container = Depends(get_container)) -> dict[str, str]:
    """Khóa công khai Ed25519 dùng kiểm chứng niêm phong và gốc audit — công khai, không cần đăng nhập."""
    return {
        "key_id": c.signer.key_id,
        "public_key_pem": c.signer.public_pem(),
        "public_key_b64": base64.b64encode(c.signer.public_raw).decode(),
    }
