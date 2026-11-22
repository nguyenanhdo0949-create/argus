"""Nhật ký kiểm toán chuỗi băm (Phần IV.5).

    h_0 = SHA-256("ARGUS-GENESIS" ‖ org_id)
    h_i = SHA-256(h_{i−1} ‖ canonical_json(record_i))
    Root_ngày = MerkleRoot(h của mọi bản ghi trong ngày) → ký Ed25519

Ghi tuần tự theo từng tổ chức nhờ advisory lock trong giao dịch → `seq` liên tục, không hở.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from argus_api.db.models import AuditDailyRoot, AuditRecord
from argus_api.domain.merkle import merkle_root
from argus_api.security.signing import Signer

GENESIS = b"ARGUS-GENESIS"


def canonical_json(obj: Any) -> bytes:
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str
    ).encode("utf-8")


def genesis_hash(org_id: uuid.UUID) -> bytes:
    return hashlib.sha256(GENESIS + org_id.bytes).digest()


def record_digest(prev_hash: bytes, payload: dict[str, Any]) -> bytes:
    return hashlib.sha256(prev_hash + canonical_json(payload)).digest()


def _payload(rec: AuditRecord) -> dict[str, Any]:
    return {
        "seq": rec.seq,
        "org_id": str(rec.org_id),
        "at": rec.at.astimezone(UTC).isoformat(timespec="microseconds"),
        "actor_type": rec.actor_type,
        "actor_id": rec.actor_id,
        "action": rec.action,
        "target_type": rec.target_type,
        "target_id": rec.target_id,
        "data": rec.data,
        "ip": rec.ip,
    }


@dataclass(frozen=True)
class VerifyResult:
    ok: bool
    count: int
    last_seq: int
    first_bad_seq: int | None = None
    reason: str | None = None


class AuditLog:
    async def append(
        self,
        session: AsyncSession,
        *,
        org_id: uuid.UUID,
        actor_type: str,
        actor_id: str | None,
        action: str,
        target_type: str | None = None,
        target_id: str | uuid.UUID | None = None,
        data: dict[str, Any] | None = None,
        ip: str | None = None,
    ) -> AuditRecord:
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"audit:{org_id}"}
        )
        last = (
            await session.execute(
                select(AuditRecord.seq, AuditRecord.hash)
                .where(AuditRecord.org_id == org_id)
                .order_by(AuditRecord.seq.desc())
                .limit(1)
            )
        ).first()
        seq = (last.seq + 1) if last else 1
        prev = bytes(last.hash) if last else genesis_hash(org_id)
        # Chuẩn hóa data qua JSON để giá trị băm == giá trị đọc lại từ JSONB
        clean_data: dict[str, Any] = json.loads(canonical_json(data or {}))
        rec = AuditRecord(
            org_id=org_id,
            seq=seq,
            at=datetime.now(UTC),
            actor_type=actor_type,
            actor_id=actor_id,
            action=action,
            target_type=target_type,
            target_id=str(target_id) if target_id is not None else None,
            data=clean_data,
            ip=ip,
            prev_hash=prev,
            hash=b"",
        )
        rec.hash = record_digest(prev, _payload(rec))
        session.add(rec)
        await session.flush()
        return rec

    async def verify(
        self, session: AsyncSession, org_id: uuid.UUID, batch: int = 2000
    ) -> VerifyResult:
        prev = genesis_hash(org_id)
        expected_seq = 1
        count = 0
        after = 0
        while True:
            rows = (
                await session.scalars(
                    select(AuditRecord)
                    .where(AuditRecord.org_id == org_id, AuditRecord.seq > after)
                    .order_by(AuditRecord.seq)
                    .limit(batch)
                )
            ).all()
            if not rows:
                break
            for rec in rows:
                if rec.seq != expected_seq:
                    return VerifyResult(
                        False, count, after, rec.seq, f"Thiếu bản ghi trước seq={rec.seq}"
                    )
                if bytes(rec.prev_hash) != prev:
                    return VerifyResult(False, count, after, rec.seq, "Liên kết prev_hash bị đứt")
                digest = record_digest(prev, _payload(rec))
                if digest != bytes(rec.hash):
                    return VerifyResult(False, count, after, rec.seq, "Nội dung bản ghi đã bị sửa")
                prev = digest
                expected_seq += 1
                count += 1
                after = rec.seq
        return VerifyResult(True, count, after)

    async def sign_day(
        self, session: AsyncSession, org_id: uuid.UUID, day: date, signer: Signer
    ) -> AuditDailyRoot | None:
        start = datetime.combine(day, time.min, tzinfo=UTC)
        end = start + timedelta(days=1)
        rows = (
            await session.execute(
                select(AuditRecord.seq, AuditRecord.hash)
                .where(AuditRecord.org_id == org_id, AuditRecord.at >= start, AuditRecord.at < end)
                .order_by(AuditRecord.seq)
            )
        ).all()
        if not rows:
            return None
        root = merkle_root([bytes(r.hash) for r in rows])
        message = root + org_id.bytes + day.isoformat().encode()
        daily = AuditDailyRoot(
            org_id=org_id,
            day=day,
            merkle_root=root,
            record_count=len(rows),
            first_seq=rows[0].seq,
            last_seq=rows[-1].seq,
            signature=signer.sign(message),
            key_id=signer.key_id,
            signed_at=datetime.now(UTC),
        )
        await session.merge(daily)
        return daily
