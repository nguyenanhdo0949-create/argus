"""Sự kiện phát hiện (partition theo tháng) và tổng hợp theo phút (Phần IV.6)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from argus_contracts import Behavior, EventState
from sqlalchemy import BigInteger, Float, Index, Integer, PrimaryKeyConstraint, String, func
from sqlalchemy.orm import Mapped, mapped_column

from argus_api.db.base import Base, OrgScoped
from argus_api.db.models._types import enum_check


class DetectionEventRow(OrgScoped, Base):
    __tablename__ = "detection_event"
    __table_args__ = (
        PrimaryKeyConstraint("event_id", "ts_start"),
        enum_check("behavior", Behavior),
        enum_check("state", EventState),
        Index("ix_detection_event_session_candidate_ts", "session_id", "candidate_id", "ts_start"),
        {"postgresql_partition_by": "RANGE (ts_start)"},
    )

    event_id: Mapped[uuid.UUID]
    ts_start: Mapped[datetime]
    ts_end: Mapped[datetime | None]
    session_id: Mapped[uuid.UUID]
    room_id: Mapped[uuid.UUID]
    seat_id: Mapped[uuid.UUID | None]
    seat_label: Mapped[str | None] = mapped_column(String(16))
    candidate_id: Mapped[uuid.UUID | None]
    track_id: Mapped[int | None] = mapped_column(Integer)
    behavior: Mapped[str] = mapped_column(String(32))
    state: Mapped[str] = mapped_column(String(8))
    confidence: Mapped[float] = mapped_column(Float)
    log_lr: Mapped[float] = mapped_column(Float)
    p_candidate: Mapped[float | None] = mapped_column(Float)
    features: Mapped[dict[str, Any]]
    evidence: Mapped[list[Any]]
    model_versions: Mapped[dict[str, Any]]
    edge_node_id: Mapped[uuid.UUID | None]  # NULL = nguồn ứng dụng thi (features.source)
    seq: Mapped[int] = mapped_column(BigInteger)
    received_at: Mapped[datetime] = mapped_column(server_default=func.now())


class SignalMinuteRow(OrgScoped, Base):
    __tablename__ = "signal_minute"
    __table_args__ = (PrimaryKeyConstraint("session_id", "candidate_id", "minute"),)

    session_id: Mapped[uuid.UUID]
    candidate_id: Mapped[uuid.UUID]
    minute: Mapped[datetime]
    metrics: Mapped[dict[str, Any]]
