from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from argus_contracts import ExamMode
from sqlalchemy import Boolean, Float, ForeignKey, Integer, LargeBinary, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from argus_api.db.base import Base, CreatedAt, OrgScoped, Timestamped, UUIDPk
from argus_api.db.models._types import enum_check, values_check


class Site(UUIDPk, Timestamped, OrgScoped, Base):
    __tablename__ = "site"
    __table_args__ = (UniqueConstraint("org_id", "code"),)

    code: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(200))
    address: Mapped[str | None] = mapped_column(String(500))


class EdgeNode(UUIDPk, Timestamped, OrgScoped, Base):
    __tablename__ = "edge_node"
    __table_args__ = (
        UniqueConstraint("org_id", "name"),
        values_check("status", ["PENDING", "ACTIVE", "REVOKED"]),
    )

    site_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("site.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="PENDING")
    activation_code_hash: Mapped[bytes | None] = mapped_column(LargeBinary)
    activation_expires_at: Mapped[datetime | None]
    api_key_hash: Mapped[bytes | None] = mapped_column(LargeBinary, unique=True)
    api_key_prefix: Mapped[str | None] = mapped_column(String(16))
    activated_at: Mapped[datetime | None]
    last_heartbeat_at: Mapped[datetime | None]
    version: Mapped[str | None] = mapped_column(String(32))
    heartbeat: Mapped[dict[str, Any]] = mapped_column(default=dict)
    #: Chứng chỉ client mTLS hiện hành (CA nội bộ cấp từ CSR của Edge) — dấu vân tay SHA-256 của DER
    cert_fingerprint: Mapped[str | None] = mapped_column(String(64))
    cert_serial: Mapped[str | None] = mapped_column(String(40))
    cert_not_after: Mapped[datetime | None]


class Room(UUIDPk, Timestamped, OrgScoped, Base):
    __tablename__ = "room"
    __table_args__ = (UniqueConstraint("org_id", "code"), enum_check("mode", ExamMode))

    site_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("site.id", ondelete="CASCADE"), index=True
    )
    edge_node_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("edge_node.id", ondelete="SET NULL")
    )
    code: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(200))
    mode: Mapped[str] = mapped_column(String(8), default=ExamMode.HALL.value)
    width_m: Mapped[float] = mapped_column(Float, default=8.0)
    depth_m: Mapped[float] = mapped_column(Float, default=7.0)
    layout: Mapped[dict[str, Any]] = mapped_column(default=dict)


class Seat(UUIDPk, OrgScoped, Base):
    __tablename__ = "seat"
    __table_args__ = (
        UniqueConstraint("room_id", "label"),
        UniqueConstraint("room_id", "row", "col"),
    )

    room_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("room.id", ondelete="CASCADE"), index=True
    )
    label: Mapped[str] = mapped_column(String(16))
    row: Mapped[int] = mapped_column(Integer)
    col: Mapped[int] = mapped_column(Integer)
    x_m: Mapped[float] = mapped_column(Float)
    y_m: Mapped[float] = mapped_column(Float)
    orientation_deg: Mapped[float] = mapped_column(Float, default=0.0)
    is_accessible: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Device(UUIDPk, Timestamped, OrgScoped, Base):
    __tablename__ = "device"
    __table_args__ = (
        values_check("kind", ["camera", "microphone", "rf_sensor", "kiosk"]),
        values_check("status", ["UNKNOWN", "OK", "DEGRADED", "OFFLINE", "TAMPERED"]),
    )

    site_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("site.id", ondelete="CASCADE"), index=True
    )
    room_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("room.id", ondelete="SET NULL"), index=True
    )
    kind: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(32), default="room_front")
    #: URI nguồn (có thể chứa tài khoản camera) — mã hóa trường (lớp dữ liệu "device")
    source_uri_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    stream_path: Mapped[str | None] = mapped_column(String(128))
    config: Mapped[dict[str, Any]] = mapped_column(default=dict)
    status: Mapped[str] = mapped_column(String(16), default="UNKNOWN")
    last_seen_at: Mapped[datetime | None]


class CameraCalibration(UUIDPk, CreatedAt, OrgScoped, Base):
    __tablename__ = "camera_calibration"
    __table_args__ = (UniqueConstraint("device_id", "version"),)

    device_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("device.id", ondelete="CASCADE"), index=True
    )
    version: Mapped[int] = mapped_column(Integer)
    homography: Mapped[list[Any]]
    image_width: Mapped[int] = mapped_column(Integer)
    image_height: Mapped[int] = mapped_column(Integer)
    points: Mapped[list[Any]]
    yaw_deg: Mapped[float] = mapped_column(Float, default=0.0)
    reprojection_error_m: Mapped[float] = mapped_column(Float, default=0.0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[uuid.UUID | None]
