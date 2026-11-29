"""Kỳ thi, mã đề, hồ sơ chính sách, ca thi (máy trạng thái), xếp phòng/chỗ, phân công giám thị (F2)."""

from __future__ import annotations

import asyncio
import hashlib
import random
import uuid
from collections import defaultdict
from datetime import datetime
from typing import Any, Literal, cast

from argus_contracts import ExamMode, PolicyProfile, SessionStatus, default_policy
from argus_contracts.base import ApiModel
from argus_optimizer import (
    CandidateSpec,
    ProctorProblem,
    ProctorSpec,
    RoomCapacity,
    SeatingProblem,
    SeatSpec,
    SlotRoom,
    check_solution,
    distribute_to_rooms,
    solve_proctors,
    solve_seating,
)
from fastapi import APIRouter, Depends, Response
from pydantic import AwareDatetime, Field, model_validator
from sqlalchemy import Table, func, select, update
from sqlalchemy.dialects.postgresql import Range
from sqlalchemy.exc import IntegrityError

from argus_api.container import Container
from argus_api.db.models import (
    Accommodation,
    AppUser,
    Candidate,
    Exam,
    ExamSession,
    Organization,
    PolicyProfileRow,
    ProctorAssignment,
    Room,
    RoomAllocation,
    Seat,
    SeatAssignment,
    Variant,
)
from argus_api.deps import get_container, require
from argus_api.domain.state_machines import next_session_status
from argus_api.errors import Conflict, Forbidden, Unprocessable
from argus_api.modules.common import Out, audit, candidate_name, found, utcnow
from argus_api.security.authz import Perm, Principal
from argus_api.services.bus import rt_subject
from argus_api.services.outbox import enqueue
from argus_api.services.pdf import SeatPlanData, SeatPlanRoom, SeatPlanSeat, render_seat_plan

router = APIRouter(prefix="/api/v1", tags=["Kỳ thi & ca thi"])


# ── Hồ sơ chính sách ──
class PolicyIn(ApiModel):
    name: str = Field(min_length=1, max_length=100)
    rules: PolicyProfile


class PolicyOut(Out):
    id: uuid.UUID
    name: str
    version: int
    mode: str
    rules: dict[str, Any]
    created_at: Any


@router.get("/policy-profiles", response_model=list[PolicyOut])
async def list_policies(
    p: Principal = Depends(require(Perm.EXAM_READ)), c: Container = Depends(get_container)
) -> Any:
    async with c.db.session(p.org_id) as s:
        return (
            await s.scalars(
                select(PolicyProfileRow).order_by(
                    PolicyProfileRow.name, PolicyProfileRow.version.desc()
                )
            )
        ).all()


@router.get("/policy-profiles/default/{mode}")
async def default_policy_for(
    mode: ExamMode, p: Principal = Depends(require(Perm.EXAM_READ))
) -> dict[str, Any]:
    return default_policy(mode).model_dump(mode="json")


@router.post("/policy-profiles", response_model=PolicyOut, status_code=201)
async def create_policy(
    body: PolicyIn,
    p: Principal = Depends(require(Perm.POLICY_MANAGE)),
    c: Container = Depends(get_container),
) -> Any:
    """Hồ sơ bất biến: sửa = tạo phiên bản mới (ca thi đang dùng phiên bản cũ không bị ảnh hưởng)."""
    async with c.db.session(p.org_id) as s:
        latest = (
            await s.scalar(
                select(func.max(PolicyProfileRow.version)).where(PolicyProfileRow.name == body.name)
            )
            or 0
        )
        rules = body.rules.model_copy(update={"name": body.name, "version": latest + 1})
        row = PolicyProfileRow(
            org_id=p.org_id,
            name=body.name,
            version=latest + 1,
            mode=rules.mode.value,
            rules=rules.model_dump(mode="json"),
            created_by=p.user_id,
        )
        s.add(row)
        await s.flush()
        await audit(
            c,
            s,
            p,
            "policy.created",
            "policy_profile",
            row.id,
            {"name": body.name, "version": row.version},
        )
        return row


# ── Kỳ thi & mã đề ──
class ExamIn(ApiModel):
    code: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9_.-]+$")
    name: str = Field(min_length=1, max_length=200)
    subject: str | None = Field(default=None, max_length=100)
    mode: ExamMode = ExamMode.HALL
    policy_profile_id: uuid.UUID | None = None
    question_count: int | None = Field(default=None, ge=1, le=500)
    option_count: int = Field(4, ge=2, le=8)
    answer_key: str | None = Field(default=None, description="Đáp án đề gốc, vd 'ABCDDA…'")


class ExamOut(Out):
    id: uuid.UUID
    code: str
    name: str
    subject: str | None
    mode: str
    status: str
    policy_profile_id: uuid.UUID | None
    question_count: int | None
    option_count: int
    has_answer_key: bool = False


def _parse_key(raw: str, options: int) -> list[int]:
    key = []
    for ch in raw.strip().upper():
        if ch in " ,;|-":
            continue
        idx = ord(ch) - 65 if ch.isalpha() else int(ch) - 1 if ch.isdigit() else -99
        if not 0 <= idx < options:
            raise Unprocessable(f"Ký tự đáp án không hợp lệ: '{ch}'")
        key.append(idx)
    return key


def _exam_out(e: Exam) -> ExamOut:
    out = ExamOut.model_validate(e)
    out.has_answer_key = bool(e.answer_key)
    return out


@router.get("/exams", response_model=list[ExamOut])
async def list_exams(
    p: Principal = Depends(require(Perm.EXAM_READ)), c: Container = Depends(get_container)
) -> Any:
    async with c.db.session(p.org_id) as s:
        return [
            _exam_out(e)
            for e in (await s.scalars(select(Exam).order_by(Exam.created_at.desc()))).all()
        ]


@router.post("/exams", response_model=ExamOut, status_code=201)
async def create_exam(
    body: ExamIn,
    p: Principal = Depends(require(Perm.EXAM_PLAN)),
    c: Container = Depends(get_container),
) -> Any:
    key = _parse_key(body.answer_key, body.option_count) if body.answer_key else None
    if key and body.question_count and len(key) != body.question_count:
        raise Unprocessable(f"Đáp án có {len(key)} câu nhưng đề có {body.question_count} câu")
    async with c.db.session(p.org_id) as s:
        exam = Exam(
            org_id=p.org_id,
            code=body.code.upper(),
            name=body.name,
            subject=body.subject,
            mode=body.mode.value,
            status="ACTIVE",
            policy_profile_id=body.policy_profile_id,
            question_count=body.question_count or (len(key) if key else None),
            option_count=body.option_count,
            answer_key=key,
        )
        s.add(exam)
        try:
            await s.flush()
        except IntegrityError as exc:
            raise Conflict("Mã kỳ thi đã tồn tại") from exc
        await audit(c, s, p, "exam.created", "exam", exam.id, {"code": exam.code})
        return _exam_out(exam)


class VariantGenIn(ApiModel):
    count: int = Field(4, ge=1, le=24)
    shuffle_options: bool = True
    seed: int | None = None


class VariantOut(Out):
    id: uuid.UUID
    code: str
    question_order: list[int] | None
    option_maps: list[Any] | None


@router.get("/exams/{exam_id}/variants", response_model=list[VariantOut])
async def list_variants(
    exam_id: uuid.UUID,
    p: Principal = Depends(require(Perm.EXAM_READ)),
    c: Container = Depends(get_container),
) -> Any:
    async with c.db.session(p.org_id) as s:
        return (
            await s.scalars(
                select(Variant).where(Variant.exam_id == exam_id).order_by(Variant.code)
            )
        ).all()


@router.post("/exams/{exam_id}/variants/generate", response_model=list[VariantOut], status_code=201)
async def generate_variants(
    exam_id: uuid.UUID,
    body: VariantGenIn,
    p: Principal = Depends(require(Perm.EXAM_PLAN)),
    c: Container = Depends(get_container),
) -> Any:
    """Sinh mã đề bằng hoán vị Fisher–Yates có seed (ghi audit → tái lập được)."""
    seed = body.seed if body.seed is not None else random.SystemRandom().randrange(2**31)
    rng = random.Random(seed)
    async with c.db.session(p.org_id) as s:
        exam = found(await s.get(Exam, exam_id), "Kỳ thi")
        if not exam.question_count:
            raise Unprocessable("Kỳ thi chưa khai báo số câu hỏi")
        existing = (
            await s.scalar(
                select(func.count()).select_from(Variant).where(Variant.exam_id == exam_id)
            )
        ) or 0
        out = []
        for i in range(body.count):
            order = list(range(exam.question_count))
            rng.shuffle(order)
            maps = []
            for _ in order:
                opts = list(range(exam.option_count))
                if body.shuffle_options:
                    rng.shuffle(opts)
                maps.append(opts)
            v = Variant(
                org_id=p.org_id,
                exam_id=exam_id,
                code=f"{101 + existing + i}",
                question_order=order,
                option_maps=maps,
            )
            s.add(v)
            out.append(v)
        await s.flush()
        await audit(
            c, s, p, "exam.variants_generated", "exam", exam_id, {"count": body.count, "seed": seed}
        )
        return out


# ── Ca thi ──
class SessionIn(ApiModel):
    code: str = Field(min_length=1, max_length=32)
    starts_at: AwareDatetime
    ends_at: AwareDatetime

    @model_validator(mode="after")
    def _window(self) -> SessionIn:
        if self.ends_at <= self.starts_at:
            raise ValueError("Giờ kết thúc phải sau giờ bắt đầu")
        return self


class SessionOut(Out):
    id: uuid.UUID
    exam_id: uuid.UUID
    code: str
    starts_at: datetime
    ends_at: datetime
    status: str
    started_at: datetime | None
    ended_at: datetime | None
    sealed_at: datetime | None
    rooms: list[dict[str, Any]] = Field(default_factory=list)
    candidate_count: int = 0
    exam_name: str | None = None
    exam_code: str | None = None


async def _session_out(s: Any, sess: ExamSession) -> SessionOut:
    out = SessionOut.model_validate(sess)
    rows = (
        await s.execute(
            select(Room.id, Room.code, Room.name, RoomAllocation.id)
            .join(RoomAllocation, RoomAllocation.room_id == Room.id)
            .where(RoomAllocation.session_id == sess.id, RoomAllocation.status == "ACTIVE")
            .order_by(Room.code)
        )
    ).all()
    out.rooms = [
        {"room_id": str(r[0]), "code": r[1], "name": r[2], "allocation_id": str(r[3])} for r in rows
    ]
    out.candidate_count = int(
        await s.scalar(
            select(func.count())
            .select_from(SeatAssignment)
            .where(SeatAssignment.session_id == sess.id, SeatAssignment.status != "CANCELLED")
        )
        or 0
    )
    exam = await s.get(Exam, sess.exam_id)
    if exam:
        out.exam_name, out.exam_code = exam.name, exam.code
    return out


@router.post("/exams/{exam_id}/sessions", response_model=SessionOut, status_code=201)
async def create_session(
    exam_id: uuid.UUID,
    body: SessionIn,
    p: Principal = Depends(require(Perm.EXAM_PLAN)),
    c: Container = Depends(get_container),
) -> Any:
    async with c.db.session(p.org_id) as s:
        found(await s.get(Exam, exam_id), "Kỳ thi")
        sess = ExamSession(
            org_id=p.org_id,
            exam_id=exam_id,
            code=body.code.upper(),
            starts_at=body.starts_at,
            ends_at=body.ends_at,
        )
        s.add(sess)
        try:
            await s.flush()
        except IntegrityError as exc:
            raise Conflict("Mã ca thi đã tồn tại trong kỳ thi") from exc
        await s.refresh(sess)
        await audit(c, s, p, "session.created", "exam_session", sess.id, {"code": sess.code})
        return await _session_out(s, sess)


@router.get("/sessions", response_model=list[SessionOut])
async def list_sessions(
    status: SessionStatus | None = None,
    exam_id: uuid.UUID | None = None,
    p: Principal = Depends(require(Perm.EXAM_READ)),
    c: Container = Depends(get_container),
) -> Any:
    async with c.db.session(p.org_id) as s:
        q = select(ExamSession).order_by(ExamSession.starts_at.desc())
        if status:
            q = q.where(ExamSession.status == status.value)
        if exam_id:
            q = q.where(ExamSession.exam_id == exam_id)
        return [await _session_out(s, x) for x in (await s.scalars(q.limit(200))).all()]


@router.get("/sessions/{session_id}", response_model=SessionOut)
async def get_session(
    session_id: uuid.UUID,
    p: Principal = Depends(require(Perm.EXAM_READ)),
    c: Container = Depends(get_container),
) -> Any:
    async with c.db.session(p.org_id) as s:
        return await _session_out(s, found(await s.get(ExamSession, session_id), "Ca thi"))


class TransitionIn(ApiModel):
    action: Literal[
        "schedule", "open_checkin", "start", "pause", "resume", "end", "archive", "cancel"
    ]
    reason: str | None = Field(default=None, max_length=500)


_PLAN_ACTIONS = {"schedule", "cancel", "archive"}


@router.post("/sessions/{session_id}/transitions", response_model=SessionOut)
async def transition(
    session_id: uuid.UUID,
    body: TransitionIn,
    p: Principal = Depends(require(Perm.EXAM_READ)),
    c: Container = Depends(get_container),
) -> Any:
    """Chuyển trạng thái ca thi. Niêm phong (seal) đi qua /sessions/{id}/seal vì cần tính gốc Merkle."""
    need = Perm.EXAM_PLAN if body.action in _PLAN_ACTIONS else Perm.SESSION_OPERATE
    if not p.has(need):
        raise Forbidden(f"Thiếu quyền {need.value}")
    async with c.db.session(p.org_id) as s:
        sess = found(
            await s.scalar(
                select(ExamSession).where(ExamSession.id == session_id).with_for_update()
            ),
            "Ca thi",
        )
        if need is Perm.SESSION_OPERATE and not p.org_wide(Perm.SESSION_OPERATE):
            assigned = await s.scalar(
                select(func.count())
                .select_from(ProctorAssignment)
                .where(
                    ProctorAssignment.session_id == session_id,
                    ProctorAssignment.user_id == p.user_id,
                    ProctorAssignment.status == "ACTIVE",
                )
            )
            if not assigned:
                raise Forbidden("Bạn không được phân công coi ca thi này")
        new_status = next_session_status(SessionStatus(sess.status), body.action)
        now = utcnow()
        if body.action == "start":
            rooms = await s.scalar(
                select(func.count())
                .select_from(RoomAllocation)
                .where(RoomAllocation.session_id == session_id, RoomAllocation.status == "ACTIVE")
            )
            if not rooms:
                raise Unprocessable("Ca thi chưa được xếp phòng")
            exam = found(await s.get(Exam, sess.exam_id), "Kỳ thi")
            policy = default_policy(ExamMode(exam.mode))
            if exam.policy_profile_id:
                row = await s.get(PolicyProfileRow, exam.policy_profile_id)
                if row:
                    policy = PolicyProfile.model_validate(row.rules)
            sess.policy_snapshot = policy.model_dump(mode="json")
            sess.started_at = now
        elif body.action == "end":
            sess.ended_at = now
        sess.status = new_status.value
        enqueue(
            s,
            p.org_id,
            f"session.{body.action}",
            {"session_id": str(session_id), "status": new_status.value},
        )
        await audit(
            c,
            s,
            p,
            f"session.{body.action}",
            "exam_session",
            session_id,
            {"status": new_status.value, "reason": body.reason},
        )
        out = await _session_out(s, sess)
    await c.bus.publish_rt(
        rt_subject(p.org_id, "session", session_id),
        {"type": "session.status", "session_id": str(session_id), "status": new_status.value},
    )
    return out


# ── Xếp phòng & chỗ ngồi ──
class RoomsIn(ApiModel):
    room_ids: list[uuid.UUID] = Field(min_length=1, max_length=200)


@router.post("/sessions/{session_id}/rooms", response_model=SessionOut)
async def allocate_rooms(
    session_id: uuid.UUID,
    body: RoomsIn,
    p: Principal = Depends(require(Perm.EXAM_PLAN)),
    c: Container = Depends(get_container),
) -> Any:
    async with c.db.session(p.org_id) as s:
        sess = found(await s.get(ExamSession, session_id), "Ca thi")
        if sess.status not in (SessionStatus.DRAFT.value, SessionStatus.SCHEDULED.value):
            raise Unprocessable("Chỉ xếp phòng khi ca thi chưa bắt đầu")
        window = Range(sess.starts_at, sess.ends_at, bounds="[)")
        for rid in body.room_ids:
            found(await s.get(Room, rid), "Phòng")
            exists = await s.scalar(
                select(RoomAllocation).where(
                    RoomAllocation.session_id == session_id, RoomAllocation.room_id == rid
                )
            )
            if exists:
                exists.status = "ACTIVE"
                continue
            s.add(
                RoomAllocation(
                    org_id=p.org_id, session_id=session_id, room_id=rid, time_window=window
                )
            )
        try:
            await s.flush()
        except IntegrityError as exc:
            raise Conflict("Phòng đã được xếp cho một ca thi khác trùng khung giờ") from exc
        await audit(
            c,
            s,
            p,
            "session.rooms_allocated",
            "exam_session",
            session_id,
            {"rooms": [str(r) for r in body.room_ids]},
        )
        return await _session_out(s, sess)


class SeatAllocIn(ApiModel):
    candidate_ids: list[uuid.UUID] | None = Field(
        default=None, description="Bỏ trống = theo class_groups"
    )
    class_groups: list[str] | None = None
    separate_groups: bool = True
    conflict_pairs: list[tuple[uuid.UUID, uuid.UUID]] = Field(default_factory=list)
    min_conflict_distance_m: float = Field(2.5, ge=0)
    neighbor_distance_m: float = Field(1.75, gt=0.5, le=5)
    seed: int | None = None
    time_limit_s: float = Field(10.0, gt=0, le=120)


class SeatAllocReport(ApiModel):
    session_id: uuid.UUID
    seed: int
    rooms: list[dict[str, Any]]
    assigned: int
    hard_constraint_violations: list[str]
    messages: list[str]


@router.post("/sessions/{session_id}/allocate-seats", response_model=SeatAllocReport)
async def allocate_seats(
    session_id: uuid.UUID,
    body: SeatAllocIn,
    p: Principal = Depends(require(Perm.EXAM_PLAN)),
    c: Container = Depends(get_container),
) -> SeatAllocReport:
    """Bài toán 1 (VI.4): rải thí sinh vào các phòng rồi giải CP-SAT từng phòng (song song)."""
    seed = body.seed if body.seed is not None else random.SystemRandom().randrange(2**31)
    async with c.db.session(p.org_id) as s:
        sess = found(await s.get(ExamSession, session_id), "Ca thi")
        if sess.status not in (
            SessionStatus.DRAFT.value,
            SessionStatus.SCHEDULED.value,
            SessionStatus.CHECK_IN.value,
        ):
            raise Unprocessable("Không thể xếp chỗ khi ca thi đã bắt đầu")
        allocations = (
            await s.scalars(
                select(RoomAllocation).where(
                    RoomAllocation.session_id == session_id, RoomAllocation.status == "ACTIVE"
                )
            )
        ).all()
        if not allocations:
            raise Unprocessable("Ca thi chưa được xếp phòng")
        q = select(Candidate).where(Candidate.is_active)
        if body.candidate_ids:
            q = q.where(Candidate.id.in_(body.candidate_ids))
        elif body.class_groups:
            q = q.where(Candidate.class_group.in_(body.class_groups))
        cands = (await s.scalars(q)).all()
        if not cands:
            raise Unprocessable("Không có thí sinh nào để xếp")
        needs_acc = set(
            (
                await s.scalars(
                    select(Accommodation.candidate_id).where(
                        Accommodation.candidate_id.in_([x.id for x in cands]),
                        Accommodation.kind == "accessible_seat",
                    )
                )
            ).all()
        )
        variants = (
            await s.scalars(
                select(Variant).where(Variant.exam_id == sess.exam_id).order_by(Variant.code)
            )
        ).all()
        variant_codes = [v.code for v in variants] or ["GOC"]
        seats_by_room: dict[uuid.UUID, list[Seat]] = {}
        for a in allocations:
            seats_by_room[a.room_id] = list(
                (
                    await s.scalars(select(Seat).where(Seat.room_id == a.room_id, Seat.is_active))
                ).all()
            )
        specs = [CandidateSpec(str(x.id), x.class_group, x.id in needs_acc) for x in cands]
        caps = [
            RoomCapacity(str(rid), len(seats), sum(st.is_accessible for st in seats))
            for rid, seats in seats_by_room.items()
        ]
        try:
            per_room = distribute_to_rooms(specs, caps, seed=seed)
        except ValueError as exc:
            raise Unprocessable(str(exc)) from exc
        conflict = [(str(a), str(b)) for a, b in body.conflict_pairs]

        def _solve(rid: str, members: list[CandidateSpec]) -> tuple[str, Any, SeatingProblem]:
            seats = seats_by_room[uuid.UUID(rid)]
            prob = SeatingProblem(
                seats=[
                    SeatSpec(str(st.id), st.row, st.col, st.x_m, st.y_m, st.is_accessible)
                    for st in seats
                ],
                candidates=members,
                variants=variant_codes,
                neighbor_distance=body.neighbor_distance_m,
                separate_groups=body.separate_groups,
                conflict_pairs=conflict,
                min_conflict_distance=body.min_conflict_distance_m,
                seed=seed,
                time_limit_s=body.time_limit_s,
            )
            return rid, solve_seating(prob), prob

        results = await asyncio.gather(
            *(asyncio.to_thread(_solve, rid, m) for rid, m in per_room.items() if m)
        )
        violations: list[str] = []
        messages: list[str] = []
        room_reports = []
        for rid, sol, prob in results:
            if sol.status == "INFEASIBLE":
                raise Unprocessable("Không xếp được chỗ: " + "; ".join(sol.messages))
            violations += check_solution(prob, sol)
            messages += sol.messages
            room_reports.append(
                {
                    "room_id": rid,
                    "status": sol.status,
                    "method": sol.method,
                    "candidates": len(sol.assignment),
                    "group_adjacencies": sol.group_adjacencies,
                    "variant_conflicts": sol.variant_conflicts,
                    "variant_balance": sol.balance,
                    "solve_time_s": round(sol.solve_time_s, 3),
                }
            )
        if violations:
            raise Unprocessable("Lời giải vi phạm ràng buộc cứng: " + "; ".join(violations[:5]))
        # Ghi kết quả: hủy xếp cũ rồi thêm mới (cùng giao dịch)
        await s.execute(
            update(SeatAssignment)
            .where(SeatAssignment.session_id == session_id)
            .values(status="CANCELLED")
        )
        await s.flush()
        await s.execute(
            cast(Table, SeatAssignment.__table__)
            .delete()
            .where(SeatAssignment.session_id == session_id, SeatAssignment.status == "CANCELLED")
        )
        alloc_by_room = {str(a.room_id): a for a in allocations}
        variant_by_code = {v.code: v.id for v in variants}
        window = Range(sess.starts_at, sess.ends_at, bounds="[)")
        assigned = 0
        for rid, sol, _ in results:
            for cand_id, seat_id in sol.assignment.items():
                s.add(
                    SeatAssignment(
                        org_id=p.org_id,
                        session_id=session_id,
                        room_allocation_id=alloc_by_room[rid].id,
                        seat_id=uuid.UUID(seat_id),
                        candidate_id=uuid.UUID(cand_id),
                        variant_id=variant_by_code.get(sol.variant_of_seat[seat_id]),
                        time_window=window,
                    )
                )
                assigned += 1
        try:
            await s.flush()
        except IntegrityError as exc:
            raise Conflict("Có thí sinh đang được xếp vào một ca thi khác trùng khung giờ") from exc
        await audit(
            c,
            s,
            p,
            "session.seats_allocated",
            "exam_session",
            session_id,
            {"seed": seed, "assigned": assigned, "rooms": len(results)},
        )
        return SeatAllocReport(
            session_id=session_id,
            seed=seed,
            rooms=room_reports,
            assigned=assigned,
            hard_constraint_violations=[],
            messages=sorted(set(messages)),
        )


@router.get("/sessions/{session_id}/seat-plan")
async def seat_plan(
    session_id: uuid.UUID,
    p: Principal = Depends(require(Perm.EXAM_READ)),
    c: Container = Depends(get_container),
) -> dict[str, Any]:
    async with c.db.session(p.org_id) as s:
        found(await s.get(ExamSession, session_id), "Ca thi")
        rows = (
            await s.execute(
                select(SeatAssignment, Seat, Room, Candidate, Variant)
                .join(Seat, Seat.id == SeatAssignment.seat_id)
                .join(Room, Room.id == Seat.room_id)
                .join(Candidate, Candidate.id == SeatAssignment.candidate_id)
                .outerjoin(Variant, Variant.id == SeatAssignment.variant_id)
                .where(
                    SeatAssignment.session_id == session_id, SeatAssignment.status != "CANCELLED"
                )
                .order_by(Room.code, Seat.row, Seat.col)
            )
        ).all()
        rooms: dict[str, dict[str, Any]] = {}
        for sa, seat, room, cand, var in rows:
            r = rooms.setdefault(
                str(room.id),
                {"room_id": str(room.id), "code": room.code, "name": room.name, "seats": []},
            )
            r["seats"].append(
                {
                    "seat_assignment_id": str(sa.id),
                    "seat_id": str(seat.id),
                    "label": seat.label,
                    "row": seat.row,
                    "col": seat.col,
                    "x_m": seat.x_m,
                    "y_m": seat.y_m,
                    "candidate_id": str(cand.id),
                    "candidate_code": cand.code,
                    "candidate_name": await candidate_name(c, s, cand),
                    "class_group": cand.class_group,
                    "variant": var.code if var else None,
                    "status": sa.status,
                }
            )
        return {"session_id": str(session_id), "rooms": list(rooms.values())}


@router.get("/sessions/{session_id}/seat-plan.pdf")
async def seat_plan_pdf(
    session_id: uuid.UUID,
    p: Principal = Depends(require(Perm.EXAM_READ)),
    c: Container = Depends(get_container),
) -> Response:
    """Sơ đồ chỗ ngồi để dán cửa phòng + danh sách ký tên (mỗi phòng 2 trang, A4 ngang).

    Khác bản JSON: vẽ cả ghế trống để giám thị đối chiếu đúng vị trí trong phòng.
    """
    async with c.db.session(p.org_id) as s:
        sess = found(await s.get(ExamSession, session_id), "Ca thi")
        exam = found(await s.get(Exam, sess.exam_id), "Kỳ thi")
        org = found(await s.get(Organization, p.org_id), "Tổ chức")
        rooms = (
            await s.scalars(
                select(Room)
                .join(RoomAllocation, RoomAllocation.room_id == Room.id)
                .where(RoomAllocation.session_id == session_id, RoomAllocation.status == "ACTIVE")
                .order_by(Room.code)
            )
        ).all()
        if not rooms:
            raise Unprocessable("Ca thi chưa được xếp phòng")
        seats = (
            await s.scalars(
                select(Seat)
                .where(Seat.room_id.in_([r.id for r in rooms]), Seat.is_active.is_(True))
                .order_by(Seat.row, Seat.col)
            )
        ).all()
        assigned = {
            sa.seat_id: (sa, cand, var)
            for sa, cand, var in (
                await s.execute(
                    select(SeatAssignment, Candidate, Variant)
                    .join(Candidate, Candidate.id == SeatAssignment.candidate_id)
                    .outerjoin(Variant, Variant.id == SeatAssignment.variant_id)
                    .where(
                        SeatAssignment.session_id == session_id,
                        SeatAssignment.status != "CANCELLED",
                    )
                )
            ).all()
        }
        plan_rooms: list[SeatPlanRoom] = []
        for room in rooms:
            items: list[SeatPlanSeat] = []
            for seat in (x for x in seats if x.room_id == room.id):
                hit = assigned.get(seat.id)
                if hit is None:
                    items.append(SeatPlanSeat(seat.label, seat.row, seat.col))
                    continue
                _, cand, var = hit
                items.append(
                    SeatPlanSeat(
                        seat.label,
                        seat.row,
                        seat.col,
                        candidate_code=cand.code,
                        candidate_name=await candidate_name(c, s, cand),
                        class_group=cand.class_group,
                        variant=var.code if var else None,
                    )
                )
            plan_rooms.append(SeatPlanRoom(room.code, room.name, items))
        pdf = render_seat_plan(
            SeatPlanData(
                org_name=org.name,
                exam_name=exam.name,
                session_code=sess.code,
                starts_at=sess.starts_at,
                ends_at=sess.ends_at,
                rooms=plan_rooms,
                generated_at=utcnow(),
            )
        )
        await audit(
            c,
            s,
            p,
            "session.seat_plan_exported",
            "exam_session",
            sess.id,
            {"sha256": hashlib.sha256(pdf).hexdigest(), "rooms": len(plan_rooms)},
        )
    return Response(
        pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="so-do-phong-thi-{sess.code}.pdf"',
            "Cache-Control": "no-store",
        },
    )


# ── Phân công giám thị ──
class ProctorManualIn(ApiModel):
    room_id: uuid.UUID
    user_id: uuid.UUID
    duty: Literal["GT1", "GT2", "FLOOR"] = "GT1"


@router.post("/sessions/{session_id}/proctors", status_code=201)
async def assign_proctor(
    session_id: uuid.UUID,
    body: ProctorManualIn,
    p: Principal = Depends(require(Perm.EXAM_PLAN)),
    c: Container = Depends(get_container),
) -> dict[str, str]:
    async with c.db.session(p.org_id) as s:
        sess = found(await s.get(ExamSession, session_id), "Ca thi")
        alloc = found(
            await s.scalar(
                select(RoomAllocation).where(
                    RoomAllocation.session_id == session_id,
                    RoomAllocation.room_id == body.room_id,
                    RoomAllocation.status == "ACTIVE",
                )
            ),
            "Phòng thi của ca",
        )
        found(await s.get(AppUser, body.user_id), "Giám thị")
        pa = ProctorAssignment(
            org_id=p.org_id,
            session_id=session_id,
            room_allocation_id=alloc.id,
            user_id=body.user_id,
            duty=body.duty,
            time_window=Range(sess.starts_at, sess.ends_at, bounds="[)"),
        )
        s.add(pa)
        try:
            await s.flush()
        except IntegrityError as exc:
            raise Conflict(
                "Giám thị đã được phân công một ca khác trùng khung giờ (hoặc đã có trong phòng này)"
            ) from exc
        await audit(
            c,
            s,
            p,
            "session.proctor_assigned",
            "exam_session",
            session_id,
            {"user_id": str(body.user_id), "room_id": str(body.room_id), "duty": body.duty},
        )
        return {"id": str(pa.id)}


class ProctorOptimizeIn(ApiModel):
    session_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)
    proctor_user_ids: list[uuid.UUID] = Field(min_length=1, max_length=2000)
    required_per_room: int = Field(2, ge=1, le=4)
    max_pair_repeats: int = Field(2, ge=1, le=20)
    building_gap_min: int = Field(30, ge=0, le=240)
    time_limit_s: float = Field(10.0, ge=1.0, le=120.0)
    seed: int | None = None
    apply: bool = True


@router.post("/exams/{exam_id}/assign-proctors")
async def optimize_proctors(
    exam_id: uuid.UUID,
    body: ProctorOptimizeIn,
    p: Principal = Depends(require(Perm.EXAM_PLAN)),
    c: Container = Depends(get_container),
) -> dict[str, Any]:
    """Bài toán 2 (VI.5): phân công công bằng, chống xung đột lợi ích; vô nghiệm thì giải thích."""
    seed = body.seed if body.seed is not None else random.SystemRandom().randrange(2**31)
    async with c.db.session(p.org_id) as s:
        exam = found(await s.get(Exam, exam_id), "Kỳ thi")
        sessions = (
            await s.scalars(
                select(ExamSession).where(
                    ExamSession.id.in_(body.session_ids), ExamSession.exam_id == exam_id
                )
            )
        ).all()
        users = (
            await s.scalars(
                select(AppUser).where(AppUser.id.in_(body.proctor_user_ids), AppUser.is_active)
            )
        ).all()
        slot_rooms: list[SlotRoom] = []
        alloc_index: dict[tuple[str, str], RoomAllocation] = {}
        for sess in sessions:
            allocs = (
                await s.scalars(
                    select(RoomAllocation).where(
                        RoomAllocation.session_id == sess.id, RoomAllocation.status == "ACTIVE"
                    )
                )
            ).all()
            for a in allocs:
                room = await s.get(Room, a.room_id)
                members = (
                    await s.execute(
                        select(Candidate.id, Candidate.class_group)
                        .join(SeatAssignment, SeatAssignment.candidate_id == Candidate.id)
                        .where(
                            SeatAssignment.room_allocation_id == a.id,
                            SeatAssignment.status != "CANCELLED",
                        )
                    )
                ).all()
                local = sess.starts_at.astimezone()
                slot_rooms.append(
                    SlotRoom(
                        slot_id=str(sess.id),
                        room_id=str(a.room_id),
                        day=local.date().isoformat(),
                        start_min=local.hour * 60 + local.minute,
                        end_min=local.hour * 60
                        + local.minute
                        + int((sess.ends_at - sess.starts_at).total_seconds() // 60),
                        building=str((room.layout or {}).get("building", "")) if room else "",
                        subject=exam.subject or "",
                        groups=frozenset(g for _, g in members if g),
                        candidates=frozenset(str(cid) for cid, _ in members),
                        required=body.required_per_room,
                        label=f"{sess.code}/{room.code if room else a.room_id}",
                    )
                )
                alloc_index[(str(sess.id), str(a.room_id))] = a
        specs = [
            ProctorSpec(
                id=str(u.id),
                name=u.full_name,
                can_lead=bool(u.attributes.get("can_lead", True)),
                unavailable_slots=frozenset(u.attributes.get("unavailable_session_ids", [])),
                subjects=frozenset(u.attributes.get("subjects", [])),
                homeroom_groups=frozenset(u.attributes.get("homeroom_groups", [])),
                related_candidates=frozenset(u.attributes.get("related_candidate_ids", [])),
                max_per_day=int(u.attributes.get("max_per_day", 3)),
            )
            for u in users
        ]
        problem = ProctorProblem(
            specs,
            slot_rooms,
            max_pair_repeats=body.max_pair_repeats,
            building_gap_min=body.building_gap_min,
            time_limit_s=body.time_limit_s,
            seed=seed,
        )
        sol = await asyncio.to_thread(solve_proctors, problem)
        if sol.status not in ("OPTIMAL", "FEASIBLE"):
            await audit(
                c,
                s,
                p,
                "exam.proctor_optimization_failed",
                "exam",
                exam_id,
                {"reasons": sol.reasons[:5], "seed": seed},
            )
            return {"status": sol.status, "reasons": sol.reasons, "seed": seed, "assignments": []}
        if body.apply:
            await s.execute(
                update(ProctorAssignment)
                .where(ProctorAssignment.session_id.in_([x.id for x in sessions]))
                .values(status="CANCELLED")
            )
            await s.flush()
            await s.execute(
                cast(Table, ProctorAssignment.__table__)
                .delete()
                .where(
                    ProctorAssignment.session_id.in_([x.id for x in sessions]),
                    ProctorAssignment.status == "CANCELLED",
                )
            )
            sess_by_id = {str(x.id): x for x in sessions}
            for slot_id, room_id, user_id, duty in sol.assignments:
                sess = sess_by_id[slot_id]
                s.add(
                    ProctorAssignment(
                        org_id=p.org_id,
                        session_id=sess.id,
                        room_allocation_id=alloc_index[(slot_id, room_id)].id,
                        user_id=uuid.UUID(user_id),
                        duty=duty,
                        time_window=Range(sess.starts_at, sess.ends_at, bounds="[)"),
                    )
                )
            try:
                await s.flush()
            except IntegrityError as exc:
                raise Conflict(
                    "Có giám thị trùng lịch với ca thi khác ngoài phạm vi tối ưu"
                ) from exc
        await audit(
            c,
            s,
            p,
            "exam.proctors_assigned",
            "exam",
            exam_id,
            {
                "seed": seed,
                "assignments": len(sol.assignments),
                "load_spread": sol.load_spread,
                "status": sol.status,
            },
        )
        names = {str(u.id): u.full_name for u in users}
        grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
        for slot_id, room_id, user_id, duty in sol.assignments:
            grouped[f"{slot_id}/{room_id}"].append(
                {"user_id": user_id, "name": names.get(user_id, ""), "duty": duty}
            )
        return {
            "status": sol.status,
            "seed": seed,
            "load_spread": sol.load_spread,
            "loads": sol.loads,
            "assignments": grouped,
            "solve_time_s": round(sol.solve_time_s, 3),
            "notes": sol.notes,
        }


@router.get("/sessions/{session_id}/proctors")
async def list_session_proctors(
    session_id: uuid.UUID,
    p: Principal = Depends(require(Perm.EXAM_READ)),
    c: Container = Depends(get_container),
) -> list[dict[str, Any]]:
    async with c.db.session(p.org_id) as s:
        rows = (
            await s.execute(
                select(ProctorAssignment, AppUser, Room)
                .join(AppUser, AppUser.id == ProctorAssignment.user_id)
                .join(RoomAllocation, RoomAllocation.id == ProctorAssignment.room_allocation_id)
                .join(Room, Room.id == RoomAllocation.room_id)
                .where(
                    ProctorAssignment.session_id == session_id, ProctorAssignment.status == "ACTIVE"
                )
                .order_by(Room.code, ProctorAssignment.duty)
            )
        ).all()
        return [
            {
                "id": str(pa.id),
                "user_id": str(u.id),
                "name": u.full_name,
                "username": u.username,
                "room_id": str(r.id),
                "room_code": r.code,
                "duty": pa.duty,
            }
            for pa, u, r in rows
        ]
