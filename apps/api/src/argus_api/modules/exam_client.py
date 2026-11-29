"""API cho ứng dụng thi trên máy thí sinh (CBT/Remote, chế độ trình duyệt "nhẹ").

Xác thực bằng token phiên thi (giám thị cấp sau khi check-in, xem telemetry.candidate_token) — không
dùng tài khoản người dùng. Thí sinh chỉ thấy thông tin của CHÍNH MÌNH; không bao giờ trả đáp án đúng
hay điểm. Phiếu trả lời lưu theo mã đề của thí sinh và quy đổi về đề gốc ngay khi lưu (để chấm và để
hậu kiểm thông đồng dùng chung bảng response_sheet với phiếu nhập từ CSV).
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime
from typing import Any

from argus_analytics.collusion import canonicalize
from argus_contracts import SessionStatus
from argus_contracts.base import ApiModel
from fastapi import APIRouter, Depends, Request
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from argus_api.container import Container
from argus_api.db.models import (
    Candidate,
    Exam,
    ExamSession,
    ResponseSheet,
    Room,
    RoomAllocation,
    Seat,
    SeatAssignment,
    Variant,
)
from argus_api.deps import get_container
from argus_api.errors import Conflict, Unauthorized, Unprocessable
from argus_api.modules.common import candidate_name, found, utcnow

router = APIRouter(prefix="/api/v1/exam-client", tags=["Ứng dụng thi (CBT/Remote)"])
LETTERS = "ABCDEFGH"


def _claims(request: Request, c: Container) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer "):
        raise Unauthorized("Thiếu token phiên thi")
    claims = c.tokens.decode(header.split(" ", 1)[1], "candidate")
    return uuid.UUID(claims["org"]), uuid.UUID(claims["ses"]), uuid.UUID(claims["sa"])


class ExamClientMe(ApiModel):
    candidate_code: str
    candidate_name: str
    exam_name: str
    subject: str | None
    session_code: str
    session_status: str
    starts_at: datetime
    ends_at: datetime
    room_code: str
    seat_label: str
    variant: str | None
    question_count: int
    option_count: int
    answers: list[int]
    saved_at: datetime | None
    submitted_at: datetime | None


async def _context(
    s: Any, sa_id: uuid.UUID
) -> tuple[SeatAssignment, ExamSession, Exam, Candidate, Variant | None]:
    sa = found(await s.get(SeatAssignment, sa_id), "Phân chỗ")
    sess = found(await s.get(ExamSession, sa.session_id), "Ca thi")
    exam = found(await s.get(Exam, sess.exam_id), "Kỳ thi")
    cand = found(await s.get(Candidate, sa.candidate_id), "Thí sinh")
    var = await s.get(Variant, sa.variant_id) if sa.variant_id else None
    return sa, sess, exam, cand, var


@router.get("/me", response_model=ExamClientMe)
async def me(request: Request, c: Container = Depends(get_container)) -> ExamClientMe:
    org_id, _, sa_id = _claims(request, c)
    async with c.db.session(org_id) as s:
        sa, sess, exam, cand, var = await _context(s, sa_id)
        seat = found(await s.get(Seat, sa.seat_id), "Ghế")
        alloc = found(await s.get(RoomAllocation, sa.room_allocation_id), "Phòng thi")
        room = found(await s.get(Room, alloc.room_id), "Phòng")
        sheet = await s.scalar(
            select(ResponseSheet).where(
                ResponseSheet.exam_id == exam.id, ResponseSheet.candidate_id == cand.id
            )
        )
        n = exam.question_count or (len(exam.answer_key) if exam.answer_key else 0)
        answers = (
            _from_raw(sheet.answers_raw, n)
            if sheet is not None and sheet.source == "exam_client"
            else [-1] * n
        )
        return ExamClientMe(
            candidate_code=cand.code,
            candidate_name=await candidate_name(c, s, cand),
            exam_name=exam.name,
            subject=exam.subject,
            session_code=sess.code,
            session_status=sess.status,
            starts_at=sess.starts_at,
            ends_at=sess.ends_at,
            room_code=room.code,
            seat_label=seat.label,
            variant=var.code if var else None,
            question_count=n,
            option_count=exam.option_count,
            answers=answers,
            saved_at=sheet.updated_at
            if sheet is not None and sheet.source == "exam_client"
            else None,
            submitted_at=sheet.submitted_at
            if sheet is not None and sheet.source == "exam_client"
            else None,
        )


def _to_raw(answers: list[int]) -> str:
    return "".join(LETTERS[a] if a >= 0 else "-" for a in answers)


def _from_raw(raw: str, n: int) -> list[int]:
    out = [LETTERS.index(ch) if ch in LETTERS else -1 for ch in raw[:n]]
    return out + [-1] * (n - len(out))


class AnswersIn(ApiModel):
    answers: list[int] = Field(
        max_length=500, description="Theo thứ tự câu của MÃ ĐỀ thí sinh; -1 = bỏ trống"
    )


class SaveOut(ApiModel):
    saved_at: datetime
    answered: int
    submitted_at: datetime | None = None


async def _save(request: Request, c: Container, body: AnswersIn, *, submit: bool) -> SaveOut:
    org_id, _, sa_id = _claims(request, c)
    ok, _ = await c.limiter.hit("exam-client-save", str(sa_id), limit=120, window_s=60)
    if not ok:
        raise Unprocessable("Lưu quá nhiều lần — thử lại sau ít giây")
    async with c.db.session(org_id) as s:
        sa, sess, exam, cand, var = await _context(s, sa_id)
        if sess.status != SessionStatus.IN_PROGRESS.value:
            raise Conflict("Ca thi không ở trạng thái đang thi — không thể lưu bài")
        now = utcnow()
        if now > sess.ends_at:
            raise Conflict("Đã hết giờ làm bài")
        n = exam.question_count or (len(exam.answer_key) if exam.answer_key else 0)
        if len(body.answers) != n or any(a < -1 or a >= exam.option_count for a in body.answers):
            raise Unprocessable(f"Phiếu phải có đúng {n} câu, mỗi câu -1..{exam.option_count - 1}")
        existing = await s.scalar(
            select(ResponseSheet)
            .where(ResponseSheet.exam_id == exam.id, ResponseSheet.candidate_id == cand.id)
            .with_for_update()
        )
        if existing is not None and existing.submitted_at is not None:
            raise Conflict("Bài đã nộp — không thể sửa")
        canon = canonicalize(
            list(body.answers),
            var.question_order if var else None,
            var.option_maps if var else None,
        )
        key = list(exam.answer_key or [])
        score = float(sum(1 for a, k in zip(canon, key, strict=False) if a == k)) if key else None
        answers_raw = _to_raw(body.answers)
        values = {
            "answers_raw": answers_raw,
            "answers_canonical": canon,
            "score": score,
            "variant_id": var.id if var else None,
            "session_id": sess.id,
            "source": "exam_client",
            "updated_at": now,
            "submitted_at": now if submit else None,
        }
        await s.execute(
            pg_insert(ResponseSheet)
            .values(org_id=org_id, exam_id=exam.id, candidate_id=cand.id, **values)
            .on_conflict_do_update(index_elements=["exam_id", "candidate_id"], set_=values)
        )
        if (
            submit
        ):  # nộp bài là mốc pháp lý ⇒ ghi chuỗi kiểm toán (băm phiếu, không lưu đáp án vào log)
            await c.audit.append(
                s,
                org_id=org_id,
                actor_type="candidate",
                actor_id=str(cand.id),
                action="exam_client.submitted",
                target_type="seat_assignment",
                target_id=sa.id,
                data={
                    "sha256": hashlib.sha256(answers_raw.encode()).hexdigest(),
                    "answered": sum(1 for a in body.answers if a >= 0),
                },
                ip=request.client.host if request.client else None,
            )
        return SaveOut(
            saved_at=now,
            answered=sum(1 for a in body.answers if a >= 0),
            submitted_at=now if submit else None,
        )


@router.put("/answers", response_model=SaveOut)
async def save_answers(
    body: AnswersIn, request: Request, c: Container = Depends(get_container)
) -> SaveOut:
    """Tự động lưu (gọi sau mỗi thay đổi, có giới hạn tần suất)."""
    return await _save(request, c, body, submit=False)


@router.post("/submit", response_model=SaveOut)
async def submit(
    body: AnswersIn, request: Request, c: Container = Depends(get_container)
) -> SaveOut:
    """Nộp bài: khóa phiếu, không sửa được nữa."""
    return await _save(request, c, body, submit=True)
