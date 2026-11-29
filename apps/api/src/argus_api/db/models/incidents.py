from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from argus_contracts import BehaviorFamily, IncidentStatus, Severity
from sqlalchemy import ARRAY, Float, ForeignKey, Index, Integer, PrimaryKeyConstraint, String
from sqlalchemy.orm import Mapped, mapped_column

from argus_api.db.base import Base, CreatedAt, OrgScoped, Timestamped, UUIDPk
from argus_api.db.models._types import enum_check, values_check


class Incident(UUIDPk, Timestamped, OrgScoped, Base):
    """Vụ việc = nhóm sự kiện cùng thí sinh + nhóm hành vi (Phần VI.8)."""

    __tablename__ = "incident"
    __table_args__ = (
        enum_check("status", IncidentStatus),
        enum_check("severity", Severity),
        enum_check("family", BehaviorFamily),
        Index("ix_incident_session_status", "session_id", "status"),
        Index("ix_incident_room_status", "room_id", "status"),
    )

    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("exam_session.id", ondelete="CASCADE"))
    room_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("room.id", ondelete="CASCADE"))
    seat_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("seat.id", ondelete="SET NULL"))
    seat_label: Mapped[str | None] = mapped_column(String(16))
    candidate_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("candidate.id", ondelete="SET NULL"), index=True
    )
    family: Mapped[str] = mapped_column(String(16))
    behaviors: Mapped[list[str]] = mapped_column(ARRAY(String(32)))
    severity: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(16), default=IncidentStatus.OPEN.value)
    p_cheat: Mapped[float] = mapped_column(Float, default=0.0)
    max_confidence: Mapped[float] = mapped_column(Float, default=0.0)
    explanation: Mapped[dict[str, Any]] = mapped_column(default=dict)
    event_count: Mapped[int] = mapped_column(Integer, default=0)
    opened_at: Mapped[datetime]
    last_event_at: Mapped[datetime]
    acknowledged_by: Mapped[uuid.UUID | None]
    acknowledged_at: Mapped[datetime | None]
    escalated_at: Mapped[datetime | None]
    confirmed_at: Mapped[datetime | None]
    decided_at: Mapped[datetime | None]
    closed_at: Mapped[datetime | None]
    merged_into_id: Mapped[uuid.UUID | None]
    sanction: Mapped[str | None] = mapped_column(String(500))


class IncidentEvent(OrgScoped, Base):
    __tablename__ = "incident_event"
    __table_args__ = (PrimaryKeyConstraint("incident_id", "event_id"),)

    incident_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("incident.id", ondelete="CASCADE"))
    event_id: Mapped[uuid.UUID]
    ts_start: Mapped[datetime]
    behavior: Mapped[str] = mapped_column(String(32))


class Review(UUIDPk, CreatedAt, OrgScoped, Base):
    __tablename__ = "review"
    __table_args__ = (
        values_check("stage", ["FLOOR", "CO_SIGN", "BOARD", "APPEAL"]),
        values_check(
            "decision",
            ["ACKNOWLEDGE", "CONFIRM", "DISMISS", "ESCALATE", "DECIDE", "UPHOLD", "OVERTURN"],
        ),
    )

    incident_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("incident.id", ondelete="CASCADE"), index=True
    )
    reviewer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id", ondelete="RESTRICT"))
    stage: Mapped[str] = mapped_column(String(8))
    decision: Mapped[str] = mapped_column(String(16))
    reason_code: Mapped[str | None] = mapped_column(String(64))
    notes: Mapped[str | None] = mapped_column(String(2000))


class Appeal(UUIDPk, OrgScoped, Base):
    __tablename__ = "appeal"
    __table_args__ = (values_check("status", ["OPEN", "UPHELD", "OVERTURNED"]),)

    incident_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("incident.id", ondelete="CASCADE"), index=True
    )
    submitted_at: Mapped[datetime]
    text: Mapped[str] = mapped_column(String(5000))
    submitted_by: Mapped[uuid.UUID | None]
    status: Mapped[str] = mapped_column(String(16), default="OPEN")
    decided_by: Mapped[uuid.UUID | None]
    decided_at: Mapped[datetime | None]
    decision_notes: Mapped[str | None] = mapped_column(String(2000))
