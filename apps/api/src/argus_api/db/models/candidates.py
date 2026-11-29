from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    Float,
    ForeignKey,
    Index,
    LargeBinary,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from argus_api.db.base import Base, CreatedAt, OrgScoped, Timestamped, UUIDPk
from argus_api.db.models._types import values_check

CONSENT_PURPOSES = ["BIOMETRIC_VERIFICATION", "VIDEO_MONITORING", "AUDIO_MONITORING"]


class Candidate(UUIDPk, Timestamped, OrgScoped, Base):
    """Thí sinh. Dữ liệu cá nhân mã hóa trường (lớp "pii"); số CCCD có blind index để tra cứu."""

    __tablename__ = "candidate"
    __table_args__ = (UniqueConstraint("org_id", "code"),)

    code: Mapped[str] = mapped_column(String(32))
    full_name_enc: Mapped[bytes] = mapped_column(LargeBinary)
    dob_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    national_id_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    national_id_bidx: Mapped[bytes | None] = mapped_column(LargeBinary, index=True)
    email_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    class_group: Mapped[str | None] = mapped_column(String(64), index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Consent(UUIDPk, OrgScoped, Base):
    __tablename__ = "consent"
    __table_args__ = (values_check("purpose", CONSENT_PURPOSES),)

    candidate_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("candidate.id", ondelete="CASCADE"), index=True
    )
    purpose: Mapped[str] = mapped_column(String(32))
    text_version: Mapped[str] = mapped_column(String(32))
    text_hash: Mapped[str] = mapped_column(String(64))
    granted_at: Mapped[datetime]
    withdrawn_at: Mapped[datetime | None]
    method: Mapped[str] = mapped_column(String(32), default="web")
    ip: Mapped[str | None] = mapped_column(String(64))


class FaceTemplate(UUIDPk, CreatedAt, OrgScoped, Base):
    """Mẫu khuôn mặt = embedding đã mã hóa (lớp "biometric"); mỗi thí sinh tối đa 1 mẫu hiệu lực."""

    __tablename__ = "face_template"
    __table_args__ = (
        Index(
            "uq_face_template_active",
            "candidate_id",
            unique=True,
            postgresql_where=text("is_active"),
        ),
    )

    candidate_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("candidate.id", ondelete="CASCADE"), index=True
    )
    embedding_enc: Mapped[bytes] = mapped_column(LargeBinary)
    thumbnail_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    model_version: Mapped[str] = mapped_column(String(64))
    quality: Mapped[float] = mapped_column(Float)
    liveness_score: Mapped[float | None] = mapped_column(Float)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[uuid.UUID | None]


class Accommodation(UUIDPk, CreatedAt, OrgScoped, Base):
    """Hỗ trợ đặc biệt: giảm trọng số hành vi do khuyết tật thay vì phạt (Phần VII.7)."""

    __tablename__ = "accommodation"

    candidate_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("candidate.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(64))
    notes: Mapped[str | None] = mapped_column(String(1000))
    weight_overrides: Mapped[dict[str, Any]] = mapped_column(default=dict)
    valid_until: Mapped[datetime | None]
