from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, ForeignKey, Identity, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from argus_api.db.base import Base, CreatedAt, OrgScoped, UUIDPk
from argus_api.db.models._types import values_check


class Evidence(UUIDPk, CreatedAt, OrgScoped, Base):
    __tablename__ = "evidence"
    __table_args__ = (
        values_check("kind", ["clip", "frame", "audio", "rf_log", "photo", "document"]),
        values_check("status", ["PENDING", "STORED", "VERIFIED", "FAILED"]),
        values_check("source", ["edge", "proctor", "system"]),
    )

    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("exam_session.id", ondelete="CASCADE"), index=True
    )
    incident_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("incident.id", ondelete="SET NULL"), index=True
    )
    kind: Mapped[str] = mapped_column(String(16))
    storage_key: Mapped[str] = mapped_column(String(512), unique=True)
    sha256: Mapped[str | None] = mapped_column(String(64))
    size: Mapped[int | None] = mapped_column(BigInteger)
    mime: Mapped[str] = mapped_column(String(64), default="application/octet-stream")
    captured_from: Mapped[datetime | None]
    captured_to: Mapped[datetime | None]
    camera_id: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="PENDING")
    source: Mapped[str] = mapped_column(String(8), default="edge")
    uploaded_at: Mapped[datetime | None]
    verified_at: Mapped[datetime | None]
    created_by: Mapped[str | None] = mapped_column(String(64))
    meta: Mapped[dict[str, Any]] = mapped_column(default=dict)


class Seal(UUIDPk, OrgScoped, Base):
    """Niêm phong ca thi: gốc Merkle của mọi bằng chứng + chữ ký Ed25519 (Phần VI.10)."""

    __tablename__ = "seal"

    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("exam_session.id", ondelete="CASCADE"), unique=True
    )
    merkle_root: Mapped[str] = mapped_column(String(64))
    leaf_count: Mapped[int] = mapped_column(Integer)
    signature: Mapped[str] = mapped_column(String(128))
    key_id: Mapped[str] = mapped_column(String(32))
    signed_at: Mapped[datetime]
    manifest: Mapped[dict[str, Any]]


class CustodyLog(OrgScoped, Base):
    """Chuỗi lưu giữ: ai xem/tải/xuất bằng chứng nào, lúc nào, vì sao. Chỉ thêm, không sửa."""

    __tablename__ = "custody_log"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    evidence_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("evidence.id", ondelete="CASCADE"), index=True
    )
    actor_id: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(16))
    purpose: Mapped[str | None] = mapped_column(String(200))
    at: Mapped[datetime]
    ip: Mapped[str | None] = mapped_column(String(64))
