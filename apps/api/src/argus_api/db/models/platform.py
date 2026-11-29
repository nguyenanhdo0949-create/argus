from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    ForeignKey,
    Identity,
    Index,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from argus_api.db.base import Base, CreatedAt, OrgScoped, UUIDPk
from argus_api.db.models._types import values_check

DATA_CLASSES = ["pii", "biometric", "device", "mfa", "telemetry"]


class Outbox(Base):
    """Transactional outbox: sự kiện miền ghi cùng giao dịch nghiệp vụ, relay đẩy sang NATS."""

    __tablename__ = "outbox"
    __table_args__ = (
        Index("ix_outbox_unpublished", "id", postgresql_where=text("published_at IS NULL")),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    org_id: Mapped[uuid.UUID | None]
    subject: Mapped[str] = mapped_column(String(200))
    payload: Mapped[dict[str, Any]]
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
    published_at: Mapped[datetime | None]
    attempts: Mapped[int] = mapped_column(Integer, default=0)


class DataKey(UUIDPk, CreatedAt, Base):
    """DEK đã được bọc bởi KEK (mã hóa phong bì). Xóa hàng = crypto-shredding lớp dữ liệu đó."""

    __tablename__ = "data_key"
    __table_args__ = (
        UniqueConstraint("org_id", "data_class", "version"),
        values_check("data_class", DATA_CLASSES),
    )

    org_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organization.id", ondelete="CASCADE"), index=True
    )
    data_class: Mapped[str] = mapped_column(String(16))
    version: Mapped[int] = mapped_column(Integer)
    wrapped: Mapped[bytes] = mapped_column(LargeBinary)
    kek_id: Mapped[str] = mapped_column(String(16))
    retired_at: Mapped[datetime | None]


class RetentionPolicy(UUIDPk, OrgScoped, Base):
    __tablename__ = "retention_policy"
    __table_args__ = (UniqueConstraint("org_id", "data_class"),)

    data_class: Mapped[str] = mapped_column(String(32))
    days: Mapped[int] = mapped_column(Integer)


class DeletionCertificate(UUIDPk, OrgScoped, Base):
    __tablename__ = "deletion_certificate"

    scope: Mapped[dict[str, Any]]
    items: Mapped[int] = mapped_column(Integer)
    manifest_sha256: Mapped[str] = mapped_column(String(64))
    approved_by: Mapped[str | None] = mapped_column(String(64))
    executed_at: Mapped[datetime]


class Job(UUIDPk, CreatedAt, OrgScoped, Base):
    __tablename__ = "job"
    __table_args__ = (values_check("status", ["QUEUED", "RUNNING", "DONE", "FAILED"]),)

    kind: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), default="QUEUED")
    params: Mapped[dict[str, Any]]
    result: Mapped[dict[str, Any] | None]
    error: Mapped[str | None] = mapped_column(String(2000))
    created_by: Mapped[uuid.UUID | None]
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]


class ModelVersion(UUIDPk, CreatedAt, Base):
    __tablename__ = "model_version"
    __table_args__ = (UniqueConstraint("name", "version"),)

    name: Mapped[str] = mapped_column(String(64))
    version: Mapped[str] = mapped_column(String(32))
    sha256: Mapped[str] = mapped_column(String(64))
    license: Mapped[str] = mapped_column(String(64))
    metrics: Mapped[dict[str, Any]] = mapped_column(default=dict)


class Telemetry(OrgScoped, Base):
    """Telemetry từ Exam Client (CBT/Remote) — chỉ siêu dữ liệu sự kiện, không chụp nội dung bài."""

    __tablename__ = "telemetry"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    session_id: Mapped[uuid.UUID] = mapped_column(index=True)
    candidate_id: Mapped[uuid.UUID | None]
    kind: Mapped[str] = mapped_column(String(32))
    at: Mapped[datetime]
    data: Mapped[dict[str, Any]]
