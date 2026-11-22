"""Bằng chứng: URL ký có hạn + chuỗi lưu giữ, xác minh băm, niêm phong Merkle, gói bằng chứng (VI.10)."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import struct
import tempfile
import uuid
import zipfile
from collections.abc import Iterator
from datetime import datetime
from typing import Any

from argus_contracts import SessionStatus
from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from argus_api.audit.chain import canonical_json
from argus_api.container import Container
from argus_api.db.models import CustodyLog, Evidence, ExamSession, Incident, Seal
from argus_api.deps import get_container, require
from argus_api.domain.merkle import inclusion_proof, merkle_root
from argus_api.domain.state_machines import next_session_status
from argus_api.errors import Conflict, Unprocessable
from argus_api.modules.common import audit, found, utcnow
from argus_api.security.authz import Perm, Principal
from argus_api.security.signing import verify_signature
from argus_api.services.access import require_room
from argus_api.services.outbox import enqueue

router = APIRouter(prefix="/api/v1", tags=["Bằng chứng & niêm phong"])
SEALABLE = ("STORED", "VERIFIED")


def leaf_meta(e: Evidence) -> dict[str, Any]:
    return {
        "evidence_id": str(e.id),
        "kind": e.kind,
        "storage_key": e.storage_key,
        "size": e.size,
        "mime": e.mime,
        "captured_from": e.captured_from.isoformat() if e.captured_from else None,
        "captured_to": e.captured_to.isoformat() if e.captured_to else None,
        "camera_id": e.camera_id,
        "incident_id": str(e.incident_id) if e.incident_id else None,
    }


def leaf_data(sha256_hex: str, meta: dict[str, Any]) -> bytes:
    """Lá Merkle = SHA-256(nội dung) ‖ SHA-256(metadata chuẩn hóa)."""
    return bytes.fromhex(sha256_hex) + hashlib.sha256(canonical_json(meta)).digest()


def seal_message(root: bytes, leaf_count: int, session_id: uuid.UUID, signed_at: datetime) -> bytes:
    """Thông điệp ký ràng buộc cả gốc, SỐ LÁ, ca thi và thời điểm (RFC 9162: tree_size phải được xác thực)."""
    return root + struct.pack(">Q", leaf_count) + session_id.bytes + signed_at.isoformat().encode()


class EvidenceUrl(BaseModel):
    url: str
    expires_in: int
    sha256: str | None
    mime: str


async def _guard_evidence(s: AsyncSession, p: Principal, ev: Evidence) -> None:
    if p.org_wide(Perm.EVIDENCE_VIEW):
        return
    if ev.incident_id is None:
        raise Unprocessable("Chỉ cán bộ cấp điểm thi mới xem bản ghi liên tục không gắn vụ việc")
    inc = found(await s.get(Incident, ev.incident_id), "Vụ việc")
    await require_room(s, p, Perm.EVIDENCE_VIEW, inc.room_id, utcnow())


@router.get("/evidence/{evidence_id}/url", response_model=EvidenceUrl)
async def evidence_url(
    evidence_id: uuid.UUID,
    purpose: str = Query("review", max_length=200),
    p: Principal = Depends(require(Perm.EVIDENCE_VIEW)),
    c: Container = Depends(get_container),
) -> EvidenceUrl:
    async with c.db.session(p.org_id) as s:
        ev = found(await s.get(Evidence, evidence_id), "Bằng chứng")
        await _guard_evidence(s, p, ev)
        if ev.status not in SEALABLE:
            raise Unprocessable(f"Bằng chứng chưa sẵn sàng (trạng thái {ev.status})")
        s.add(
            CustodyLog(
                org_id=p.org_id,
                evidence_id=ev.id,
                actor_id=p.actor_id,
                action="VIEW",
                purpose=purpose,
                at=utcnow(),
                ip=p.ip,
            )
        )
        ttl = c.settings.s3_url_ttl_s
        return EvidenceUrl(
            url=c.storage.presign_get(ev.storage_key, ttl),
            expires_in=ttl,
            sha256=ev.sha256,
            mime=ev.mime,
        )


@router.post("/evidence/{evidence_id}/verify")
async def verify_evidence(
    evidence_id: uuid.UUID,
    p: Principal = Depends(require(Perm.EVIDENCE_VIEW)),
    c: Container = Depends(get_container),
) -> dict[str, Any]:
    """Tính lại SHA-256 từ kho và so với giá trị đã ghi — phát hiện mọi chỉnh sửa sau khi lưu."""
    async with c.db.session(p.org_id) as s:
        ev = found(await s.get(Evidence, evidence_id), "Bằng chứng")
        await _guard_evidence(s, p, ev)
        digest, size = await c.storage.sha256_of(ev.storage_key)
        ok = digest == ev.sha256
        s.add(
            CustodyLog(
                org_id=p.org_id,
                evidence_id=ev.id,
                actor_id=p.actor_id,
                action="VERIFY",
                purpose="integrity",
                at=utcnow(),
                ip=p.ip,
            )
        )
        if not ok:
            ev.status = "FAILED"
            await audit(
                c,
                s,
                p,
                "evidence.integrity_failed",
                "evidence",
                ev.id,
                {"expected": ev.sha256, "actual": digest},
            )
        return {
            "evidence_id": str(ev.id),
            "intact": ok,
            "sha256_recorded": ev.sha256,
            "sha256_actual": digest,
            "size": size,
        }


@router.get("/evidence")
async def list_evidence(
    session_id: uuid.UUID,
    p: Principal = Depends(require(Perm.EVIDENCE_EXPORT)),
    c: Container = Depends(get_container),
) -> list[dict[str, Any]]:
    async with c.db.session(p.org_id) as s:
        rows = (
            await s.scalars(
                select(Evidence)
                .where(Evidence.session_id == session_id)
                .order_by(Evidence.captured_from)
            )
        ).all()
        return [
            {**leaf_meta(e), "sha256": e.sha256, "status": e.status, "source": e.source}
            for e in rows
        ]


class SealOut(BaseModel):
    session_id: uuid.UUID
    merkle_root: str
    leaf_count: int
    signature: str
    key_id: str
    signed_at: datetime
    valid: bool | None = None
    public_key_b64: str | None = None


async def _leaves(s: AsyncSession, session_id: uuid.UUID) -> tuple[list[Evidence], list[bytes]]:
    rows = list(
        (
            await s.scalars(
                select(Evidence).where(
                    Evidence.session_id == session_id, Evidence.status.in_(SEALABLE)
                )
            )
        ).all()
    )
    rows.sort(key=lambda e: ((e.captured_from or e.created_at).isoformat(), str(e.id)))
    return rows, [leaf_data(e.sha256 or "0" * 64, leaf_meta(e)) for e in rows]


@router.post("/sessions/{session_id}/seal", response_model=SealOut)
async def seal_session(
    session_id: uuid.UUID,
    p: Principal = Depends(require(Perm.SESSION_SEAL)),
    c: Container = Depends(get_container),
) -> SealOut:
    """Niêm phong: gốc Merkle mọi bằng chứng + chữ ký Ed25519 → ca chuyển SEALED, không nhận thêm bằng chứng."""
    async with c.db.session(p.org_id) as s:
        sess = found(
            await s.scalar(
                select(ExamSession).where(ExamSession.id == session_id).with_for_update()
            ),
            "Ca thi",
        )
        new_status = next_session_status(SessionStatus(sess.status), "seal")
        if await s.scalar(select(Seal.id).where(Seal.session_id == session_id)):
            raise Conflict("Ca thi đã được niêm phong")
        pending = await s.scalar(
            select(Evidence.id)
            .where(Evidence.session_id == session_id, Evidence.status == "PENDING")
            .limit(1)
        )
        if pending:
            raise Unprocessable(
                "Còn bằng chứng đang tải lên — chờ Edge đồng bộ xong rồi niêm phong"
            )
        rows, leaves = await _leaves(s, session_id)
        root = merkle_root(leaves)
        signed_at = utcnow()
        sig = c.signer.sign(seal_message(root, len(leaves), session_id, signed_at))
        manifest = {
            "version": 1,
            "algorithm": "RFC9162-SHA256 / Ed25519",
            "leaves": [
                {"index": i, **leaf_meta(e), "sha256": e.sha256} for i, e in enumerate(rows)
            ],
            "public_key_b64": base64.b64encode(c.signer.public_raw).decode(),
        }
        seal = Seal(
            org_id=p.org_id,
            session_id=session_id,
            merkle_root=root.hex(),
            leaf_count=len(leaves),
            signature=base64.b64encode(sig).decode(),
            key_id=c.signer.key_id,
            signed_at=signed_at,
            manifest=manifest,
        )
        s.add(seal)
        sess.status, sess.sealed_at = new_status.value, signed_at
        enqueue(
            s,
            p.org_id,
            "session.sealed",
            {"session_id": str(session_id), "merkle_root": root.hex(), "leaf_count": len(leaves)},
        )
        await audit(
            c,
            s,
            p,
            "session.sealed",
            "exam_session",
            session_id,
            {"merkle_root": root.hex(), "leaf_count": len(leaves), "key_id": c.signer.key_id},
        )
        return SealOut(
            session_id=session_id,
            merkle_root=root.hex(),
            leaf_count=len(leaves),
            signature=seal.signature,
            key_id=seal.key_id,
            signed_at=signed_at,
            valid=True,
            public_key_b64=manifest["public_key_b64"],
        )


@router.get("/sessions/{session_id}/seal", response_model=SealOut)
async def get_seal(
    session_id: uuid.UUID,
    p: Principal = Depends(require(Perm.EXAM_READ)),
    c: Container = Depends(get_container),
) -> SealOut:
    """Kiểm chứng niêm phong: tính lại gốc từ bằng chứng hiện có + kiểm tra chữ ký."""
    async with c.db.session(p.org_id) as s:
        seal = found(
            await s.scalar(select(Seal).where(Seal.session_id == session_id)), "Niêm phong"
        )
        _, leaves = await _leaves(s, session_id)
        root = merkle_root(leaves)
        pub = base64.b64decode(seal.manifest["public_key_b64"])
        sig_ok = verify_signature(
            pub,
            base64.b64decode(seal.signature),
            seal_message(
                bytes.fromhex(seal.merkle_root), seal.leaf_count, session_id, seal.signed_at
            ),
        )
        valid = sig_ok and root.hex() == seal.merkle_root and len(leaves) == seal.leaf_count
        return SealOut(
            session_id=session_id,
            merkle_root=seal.merkle_root,
            leaf_count=seal.leaf_count,
            signature=seal.signature,
            key_id=seal.key_id,
            signed_at=seal.signed_at,
            valid=valid,
            public_key_b64=seal.manifest["public_key_b64"],
        )


VERIFY_MD = """# Gói bằng chứng ARGUS — hướng dẫn kiểm chứng độc lập

1. Với mỗi file trong `files/`, tính SHA-256 và so với trường `sha256` trong `manifest.json`.
2. Lá Merkle thứ i = SHA-256(nội dung) ‖ SHA-256(JSON chuẩn hóa của metadata lá, sắp xếp khóa, không khoảng trắng).
3. Tính gốc Merkle theo RFC 9162 (băm lá 0x00, băm nút 0x01) và so với `merkle_root`.
4. Kiểm tra chữ ký Ed25519 trên: root ‖ leaf_count (8 byte big-endian) ‖ session_id (16 byte) ‖ signed_at (ISO-8601)
   bằng khóa công khai `public_key_b64`.
5. Mỗi lá có `proof` (đường dẫn bao hàm) để kiểm chứng riêng từng bằng chứng mà không cần toàn bộ gói.
"""


@router.get("/sessions/{session_id}/evidence-package")
async def evidence_package(
    session_id: uuid.UUID,
    p: Principal = Depends(require(Perm.EVIDENCE_EXPORT)),
    c: Container = Depends(get_container),
) -> StreamingResponse:
    async with c.db.session(p.org_id) as s:
        seal = found(
            await s.scalar(select(Seal).where(Seal.session_id == session_id)),
            "Niêm phong (cần niêm phong trước khi xuất gói)",
        )
        rows, leaves = await _leaves(s, session_id)
        spool = tempfile.SpooledTemporaryFile(max_size=64 * 1024 * 1024)  # noqa: SIM115 — đóng sau khi stream xong
        with zipfile.ZipFile(spool, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            entries = []
            for i, e in enumerate(rows):
                name = f"files/{i:05d}_{e.kind}_{e.id}.{e.storage_key.rsplit('.', 1)[-1]}"
                zf.writestr(name, await c.storage.get_bytes(e.storage_key))
                entries.append(
                    {
                        **leaf_meta(e),
                        "index": i,
                        "sha256": e.sha256,
                        "file": name,
                        "proof": [h.hex() for h in inclusion_proof(i, leaves)],
                    }
                )
                s.add(
                    CustodyLog(
                        org_id=p.org_id,
                        evidence_id=e.id,
                        actor_id=p.actor_id,
                        action="EXPORT",
                        purpose="evidence-package",
                        at=utcnow(),
                        ip=p.ip,
                    )
                )
            manifest = {
                "session_id": str(session_id),
                "merkle_root": seal.merkle_root,
                "leaf_count": seal.leaf_count,
                "signed_at": seal.signed_at.isoformat(),
                "signature_b64": seal.signature,
                "key_id": seal.key_id,
                "public_key_b64": seal.manifest["public_key_b64"],
                "leaves": entries,
            }
            zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            zf.writestr("VERIFY.md", VERIFY_MD)
        await audit(
            c, s, p, "evidence.package_exported", "exam_session", session_id, {"files": len(rows)}
        )
    spool.seek(0)

    def _iter() -> Iterator[bytes]:
        try:
            while chunk := spool.read(1 << 20):
                yield chunk
        finally:
            spool.close()

    return StreamingResponse(
        _iter(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="evidence-{session_id}.zip"'},
    )


def verify_package_bytes(data: bytes) -> bool:
    """Tiện ích kiểm chứng gói (dùng trong test/CLI): kiểm tra băm, gốc Merkle, chữ ký."""
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        manifest = json.loads(zf.read("manifest.json"))
        leaves = []
        for leaf in manifest["leaves"]:
            content = zf.read(leaf["file"])
            if hashlib.sha256(content).hexdigest() != leaf["sha256"]:
                return False
            meta = {
                k: leaf[k]
                for k in (
                    "evidence_id",
                    "kind",
                    "storage_key",
                    "size",
                    "mime",
                    "captured_from",
                    "captured_to",
                    "camera_id",
                    "incident_id",
                )
            }
            leaves.append(leaf_data(leaf["sha256"], meta))
        root = merkle_root(leaves)
        if root.hex() != manifest["merkle_root"]:
            return False
        msg = seal_message(
            root,
            len(leaves),
            uuid.UUID(manifest["session_id"]),
            datetime.fromisoformat(manifest["signed_at"]),
        )
        return verify_signature(
            base64.b64decode(manifest["public_key_b64"]),
            base64.b64decode(manifest["signature_b64"]),
            msg,
        )
