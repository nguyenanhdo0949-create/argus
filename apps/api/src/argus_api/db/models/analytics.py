from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    ARRAY,
    Boolean,
    Float,
    ForeignKey,
    Integer,
    SmallInteger,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from argus_api.db.base import Base, CreatedAt, OrgScoped, UUIDPk
from argus_api.db.models._types import values_check


class ResponseSheet(UUIDPk, CreatedAt, OrgScoped, Base):
    __tablename__ = "response_sheet"
    __table_args__ = (UniqueConstraint("exam_id", "candidate_id"),)

    exam_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("exam.id", ondelete="CASCADE"), index=True
    )
    session_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("exam_session.id", ondelete="SET NULL")
    )
    candidate_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("candidate.id", ondelete="CASCADE"))
    variant_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("variant.id", ondelete="SET NULL")
    )
    answers_raw: Mapped[str] = mapped_column(String(2000))
    #: Đáp án đã quy đổi về đề gốc; -1 = bỏ trống
    answers_canonical: Mapped[list[int]] = mapped_column(ARRAY(SmallInteger))
    score: Mapped[float | None] = mapped_column(Float)
    #: "import" (nhập CSV phiếu tô) | "exam_client" (thí sinh làm trên ứng dụng thi)
    source: Mapped[str] = mapped_column(String(16), default="import", server_default="import")
    updated_at: Mapped[datetime | None]
    submitted_at: Mapped[datetime | None]


class AnalysisRun(UUIDPk, CreatedAt, OrgScoped, Base):
    __tablename__ = "analysis_run"
    __table_args__ = (values_check("status", ["RUNNING", "DONE", "FAILED"]),)

    exam_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("exam.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(32))
    params: Mapped[dict[str, Any]]
    status: Mapped[str] = mapped_column(String(16), default="RUNNING")
    summary: Mapped[dict[str, Any]] = mapped_column(default=dict)
    finished_at: Mapped[datetime | None]
    created_by: Mapped[uuid.UUID | None]


class CollusionFinding(UUIDPk, OrgScoped, Base):
    __tablename__ = "collusion_finding"

    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("analysis_run.id", ondelete="CASCADE"), index=True
    )
    candidate_a: Mapped[uuid.UUID]
    candidate_b: Mapped[uuid.UUID]
    matches: Mapped[int] = mapped_column(Integer)
    wrong_matches: Mapped[int] = mapped_column(Integer)
    expected: Mapped[float] = mapped_column(Float)
    omega: Mapped[float] = mapped_column(Float)
    p_value: Mapped[float] = mapped_column(Float)
    q_value: Mapped[float] = mapped_column(Float)
    seat_distance_m: Mapped[float | None] = mapped_column(Float)
    flagged: Mapped[bool] = mapped_column(Boolean, default=False)


class IntegrityReport(UUIDPk, CreatedAt, OrgScoped, Base):
    __tablename__ = "integrity_report"
    __table_args__ = (
        UniqueConstraint("session_id", "candidate_id"),
        values_check("tier", ["GREEN", "YELLOW", "ORANGE", "RED"]),
    )

    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("exam_session.id", ondelete="CASCADE"))
    candidate_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("candidate.id", ondelete="CASCADE"))
    tier: Mapped[str] = mapped_column(String(8))
    p_max: Mapped[float] = mapped_column(Float)
    summary: Mapped[dict[str, Any]]
