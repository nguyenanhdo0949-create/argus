"""Kỳ thi, ca thi, mã đề, xếp phòng/chỗ, phân công — với ràng buộc nghiệp vụ tại CSDL (Phần IV.3)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from argus_contracts import ExamMode, SessionStatus
from sqlalchemy import (
    ARRAY,
    Boolean,
    CheckConstraint,
    Computed,
    Float,
    ForeignKey,
    Integer,
    SmallInteger,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import TSTZRANGE, ExcludeConstraint, Range
from sqlalchemy.orm import Mapped, mapped_column

from argus_api.db.base import Base, CreatedAt, OrgScoped, Timestamped, UUIDPk
from argus_api.db.models._types import enum_check, values_check


class PolicyProfileRow(UUIDPk, CreatedAt, OrgScoped, Base):
    """Hồ sơ chính sách có phiên bản — bất biến sau khi tạo (đổi = tạo phiên bản mới)."""

    __tablename__ = "policy_profile"
    __table_args__ = (UniqueConstraint("org_id", "name", "version"), enum_check("mode", ExamMode))

    name: Mapped[str] = mapped_column(String(100))
    version: Mapped[int] = mapped_column(Integer)
    mode: Mapped[str] = mapped_column(String(8))
    rules: Mapped[dict[str, Any]]
    created_by: Mapped[uuid.UUID | None]


class Exam(UUIDPk, Timestamped, OrgScoped, Base):
    __tablename__ = "exam"
    __table_args__ = (
        UniqueConstraint("org_id", "code"),
        enum_check("mode", ExamMode),
        values_check("status", ["DRAFT", "ACTIVE", "ARCHIVED"]),
    )

    code: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(200))
    subject: Mapped[str | None] = mapped_column(String(100))
    mode: Mapped[str] = mapped_column(String(8), default=ExamMode.HALL.value)
    status: Mapped[str] = mapped_column(String(16), default="DRAFT")
    policy_profile_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("policy_profile.id"))
    question_count: Mapped[int | None] = mapped_column(Integer)
    option_count: Mapped[int] = mapped_column(SmallInteger, default=4)
    #: Đáp án theo thứ tự câu hỏi của đề gốc (canonical), 0..option_count-1
    answer_key: Mapped[list[int] | None] = mapped_column(ARRAY(SmallInteger))


class Variant(UUIDPk, OrgScoped, Base):
    """Mã đề: hoán vị câu hỏi và phương án so với đề gốc — cần để quy đổi khi hậu kiểm (VI.9)."""

    __tablename__ = "variant"
    __table_args__ = (UniqueConstraint("exam_id", "code"),)

    exam_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("exam.id", ondelete="CASCADE"), index=True
    )
    code: Mapped[str] = mapped_column(String(16))
    #: question_order[i] = chỉ số câu gốc của câu thứ i trong mã đề
    question_order: Mapped[list[int] | None] = mapped_column(ARRAY(Integer))
    #: option_maps[i][k] = phương án gốc tương ứng phương án k của câu thứ i
    option_maps: Mapped[list[Any] | None]


class ExamSession(UUIDPk, Timestamped, OrgScoped, Base):
    __tablename__ = "exam_session"
    __table_args__ = (
        UniqueConstraint("exam_id", "code"),
        enum_check("status", SessionStatus),
        CheckConstraint("starts_at < ends_at", name="window_valid"),
    )

    exam_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("exam.id", ondelete="CASCADE"), index=True
    )
    code: Mapped[str] = mapped_column(String(32))
    starts_at: Mapped[datetime]
    ends_at: Mapped[datetime]
    time_window: Mapped[Range[datetime]] = mapped_column(
        TSTZRANGE, Computed("tstzrange(starts_at, ends_at, '[)')", persisted=True)
    )
    status: Mapped[str] = mapped_column(String(16), default=SessionStatus.DRAFT.value, index=True)
    #: Bản chụp hồ sơ chính sách tại thời điểm mở ca — không đổi trong ca
    policy_snapshot: Mapped[dict[str, Any] | None]
    started_at: Mapped[datetime | None]
    ended_at: Mapped[datetime | None]
    sealed_at: Mapped[datetime | None]


class RoomAllocation(UUIDPk, OrgScoped, Base):
    __tablename__ = "room_allocation"
    __table_args__ = (
        UniqueConstraint("session_id", "room_id"),
        values_check("status", ["ACTIVE", "CANCELLED"]),
        ExcludeConstraint(
            ("room_id", "="),
            ("time_window", "&&"),
            using="gist",
            where=text("status = 'ACTIVE'"),
            name="room_no_overlap",
        ),
    )

    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("exam_session.id", ondelete="CASCADE"), index=True
    )
    room_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("room.id", ondelete="RESTRICT"), index=True
    )
    time_window: Mapped[Range[datetime]] = mapped_column(TSTZRANGE)
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE")


class SeatAssignment(UUIDPk, OrgScoped, Base):
    __tablename__ = "seat_assignment"
    __table_args__ = (
        UniqueConstraint("session_id", "seat_id", name="seat_once"),
        UniqueConstraint("session_id", "candidate_id", name="candidate_once"),
        values_check("status", ["ASSIGNED", "CHECKED_IN", "ABSENT", "CANCELLED"]),
        ExcludeConstraint(
            ("candidate_id", "="),
            ("time_window", "&&"),
            using="gist",
            where=text("status <> 'CANCELLED'"),
            name="candidate_no_overlap",
        ),
    )

    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("exam_session.id", ondelete="CASCADE"), index=True
    )
    room_allocation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("room_allocation.id", ondelete="CASCADE"), index=True
    )
    seat_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("seat.id", ondelete="RESTRICT"))
    candidate_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("candidate.id", ondelete="RESTRICT"), index=True
    )
    variant_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("variant.id", ondelete="SET NULL")
    )
    time_window: Mapped[Range[datetime]] = mapped_column(TSTZRANGE)
    status: Mapped[str] = mapped_column(String(16), default="ASSIGNED")
    checked_in_at: Mapped[datetime | None]


class ProctorAssignment(UUIDPk, OrgScoped, Base):
    __tablename__ = "proctor_assignment"
    __table_args__ = (
        UniqueConstraint("room_allocation_id", "user_id"),
        values_check("duty", ["GT1", "GT2", "FLOOR"]),
        values_check("status", ["ACTIVE", "CANCELLED"]),
        ExcludeConstraint(
            ("user_id", "="),
            ("time_window", "&&"),
            using="gist",
            where=text("status = 'ACTIVE'"),
            name="proctor_no_overlap",
        ),
    )

    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("exam_session.id", ondelete="CASCADE"), index=True
    )
    room_allocation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("room_allocation.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_user.id", ondelete="RESTRICT"), index=True
    )
    duty: Mapped[str] = mapped_column(String(8), default="GT1")
    time_window: Mapped[Range[datetime]] = mapped_column(TSTZRANGE)
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE")


class CheckIn(UUIDPk, CreatedAt, OrgScoped, Base):
    __tablename__ = "check_in"
    __table_args__ = (
        values_check("method", ["FACE", "MANUAL"]),
        values_check("decision", ["ACCEPTED", "REJECTED", "MANUAL_REVIEW"]),
    )

    seat_assignment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("seat_assignment.id", ondelete="CASCADE"), index=True
    )
    method: Mapped[str] = mapped_column(String(8))
    match_score: Mapped[float | None] = mapped_column(Float)
    liveness_passed: Mapped[bool | None] = mapped_column(Boolean)
    decision: Mapped[str] = mapped_column(String(16))
    operator_id: Mapped[uuid.UUID | None]
    notes: Mapped[str | None] = mapped_column(String(1000))


class PermittedAbsence(UUIDPk, OrgScoped, Base):
    """Vắng có phép — khi quay lại phải xác thực lại khuôn mặt (chống tráo người, VI.13)."""

    __tablename__ = "permitted_absence"

    seat_assignment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("seat_assignment.id", ondelete="CASCADE"), index=True
    )
    granted_by: Mapped[uuid.UUID]
    started_at: Mapped[datetime]
    ended_at: Mapped[datetime | None]
    reverified: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str | None] = mapped_column(String(500))
