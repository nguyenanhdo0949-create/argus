"""Check-in tại cửa phòng: xác thực khuôn mặt 1:1 + liveness chủ động; vắng có phép (F4, VI.13).

Liveness chủ động (không cần mô hình riêng): kiosk chụp 3 khung theo hiệu lệnh ngẫu nhiên
"nhìn thẳng → quay TRÁI → quay PHẢI". Hệ thống kiểm tra:
  1. Mỗi khung có đúng 1 khuôn mặt, danh tính khớp mẫu (cosine ≥ ngưỡng).
  2. Hướng mặt đúng hiệu lệnh (ảnh không lật gương: quay sang trái của thí sinh ⇒ mũi lệch PHẢI ảnh).
  3. Ba khung khác nhau thật sự (chống phát lại một ảnh tĩnh).
Ảnh in/ảnh trên màn hình điện thoại không "quay đầu" được ⇒ bị loại. (Liveness thụ động bằng mô
hình chống giả mạo là phần mở rộng ở P5.)
"""

from __future__ import annotations

import hashlib
import uuid
from typing import Any

from argus_contracts import PolicyProfile, SessionStatus
from argus_contracts.base import ApiModel
from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import Field
from sqlalchemy import select

from argus_api.container import Container
from argus_api.db.models import (
    Candidate,
    CheckIn,
    ExamSession,
    PermittedAbsence,
    Room,
    RoomAllocation,
    Seat,
    SeatAssignment,
)
from argus_api.deps import get_container, require
from argus_api.errors import Unprocessable
from argus_api.modules.candidates import load_template
from argus_api.modules.common import audit, candidate_name, found, utcnow
from argus_api.security.authz import Perm, Principal
from argus_api.services.access import require_room
from argus_api.services.bus import rt_subject
from argus_api.services.face import FaceError, cosine, decode_image

router = APIRouter(prefix="/api/v1", tags=["Check-in"])
YAW_TURN = 0.12
YAW_CENTER = 0.10
DEFAULT_THRESHOLD = 0.363


class CheckInResult(ApiModel):
    decision: str
    candidate_code: str
    candidate_name: str | None = None
    room_code: str | None = None
    seat_label: str | None = None
    match_score: float | None = None
    liveness_passed: bool | None = None
    reasons: list[str] = Field(default_factory=list)


async def _locate(
    s: Any,
    session_id: uuid.UUID,
    candidate_code: str | None = None,
    *,
    national_id_bidx: bytes | None = None,
) -> tuple[SeatAssignment, Candidate, Seat, Room]:
    """Tìm chỗ ngồi theo số báo danh, hoặc theo số CCCD qua blind index (không giải mã dữ liệu, P3.10)."""
    who = (
        Candidate.national_id_bidx == national_id_bidx
        if national_id_bidx is not None
        else Candidate.code == (candidate_code or "").strip().upper()
    )
    row = (
        await s.execute(
            select(SeatAssignment, Candidate, Seat, Room)
            .join(Candidate, Candidate.id == SeatAssignment.candidate_id)
            .join(Seat, Seat.id == SeatAssignment.seat_id)
            .join(Room, Room.id == Seat.room_id)
            .where(
                SeatAssignment.session_id == session_id,
                who,
                SeatAssignment.status != "CANCELLED",
            )
        )
    ).first()
    if row is None:
        raise Unprocessable("Thí sinh không có tên trong danh sách ca thi này")
    return row[0], row[1], row[2], row[3]


@router.post("/sessions/{session_id}/check-in", response_model=CheckInResult)
async def check_in(
    session_id: uuid.UUID,
    candidate_code: str | None = Form(None, max_length=32),
    national_id: str | None = Form(None, pattern=r"^\d{12}$"),
    frame_center: UploadFile = File(...),
    frame_left: UploadFile | None = File(None),
    frame_right: UploadFile | None = File(None),
    p: Principal = Depends(require(Perm.CHECKIN_OPERATE)),
    c: Container = Depends(get_container),
) -> CheckInResult:
    frames = {"center": await frame_center.read()}
    if frame_left is not None:
        frames["left"] = await frame_left.read()
    if frame_right is not None:
        frames["right"] = await frame_right.read()
    async with c.db.session(p.org_id) as s:
        sess = found(await s.get(ExamSession, session_id), "Ca thi")
        if sess.status not in (
            SessionStatus.SCHEDULED.value,
            SessionStatus.CHECK_IN.value,
            SessionStatus.IN_PROGRESS.value,
        ):
            raise Unprocessable("Ca thi không ở trạng thái cho phép check-in")
        if (candidate_code is None) == (national_id is None):
            raise Unprocessable("Cần đúng một trong hai: số báo danh hoặc số CCCD")
        sa, cand, seat, room = await _locate(
            s,
            session_id,
            candidate_code,
            national_id_bidx=c.keyring.blind_index(p.org_id, national_id) if national_id else None,
        )
        await require_room(s, p, Perm.CHECKIN_OPERATE, room.id, utcnow())
        name = await candidate_name(c, s, cand)
        template = await load_template(c, s, p.org_id, cand.id)
        result = CheckInResult(
            decision="REJECTED",
            candidate_code=cand.code,
            candidate_name=name,
            room_code=room.code,
            seat_label=seat.label,
        )
        if template is None:
            result.decision = "MANUAL_REVIEW"
            result.reasons.append(
                "Chưa có mẫu khuôn mặt (không đồng ý sinh trắc hoặc chưa đăng ký) — xác thực bằng giấy tờ"
            )
        else:
            threshold = (
                PolicyProfile.model_validate(sess.policy_snapshot or {}).face_match_threshold
                if sess.policy_snapshot
                else DEFAULT_THRESHOLD
            )
            analyses = {}
            for label, data in frames.items():
                try:
                    analyses[label] = c.face.analyze(decode_image(data))
                except FaceError as exc:
                    result.reasons.append(f"Khung '{label}': {exc}")
            if "center" in analyses:
                center = analyses["center"]
                result.match_score = round(cosine(center.embedding, template), 4)
                if center.face_count != 1:
                    result.reasons.append("Có nhiều hơn một khuôn mặt trước camera")
                if result.match_score < threshold:
                    result.reasons.append(
                        f"Khuôn mặt không khớp mẫu đã đăng ký ({result.match_score:.2f} < {threshold:.2f})"
                    )
            if "left" in analyses and "right" in analyses and "center" in analyses:
                live = []
                if abs(analyses["center"].yaw_ratio) > YAW_CENTER:
                    live.append("Khung 'nhìn thẳng' chưa nhìn thẳng")
                if analyses["left"].yaw_ratio < YAW_TURN:
                    live.append("Chưa quay mặt sang TRÁI theo hiệu lệnh")
                if analyses["right"].yaw_ratio > -YAW_TURN:
                    live.append("Chưa quay mặt sang PHẢI theo hiệu lệnh")
                if len({hashlib.sha256(d).hexdigest() for d in frames.values()}) < len(frames):
                    live.append("Các khung hình trùng nhau (nghi phát lại ảnh tĩnh)")
                for label in ("left", "right"):
                    if cosine(analyses[label].embedding, template) < threshold * 0.85:
                        live.append(f"Danh tính ở khung '{label}' không nhất quán")
                result.liveness_passed = not live
                result.reasons += live
            elif len(frames) > 1:
                result.reasons.append("Thiếu khung liveness")
            if not result.reasons and result.liveness_passed is not False:
                result.decision = "ACCEPTED"
        s.add(
            CheckIn(
                org_id=p.org_id,
                seat_assignment_id=sa.id,
                method="FACE",
                match_score=result.match_score,
                liveness_passed=result.liveness_passed,
                decision=result.decision,
                operator_id=p.user_id,
                notes="; ".join(result.reasons)[:1000] or None,
            )
        )
        if result.decision == "ACCEPTED":
            sa.status = "CHECKED_IN"
            sa.checked_in_at = utcnow()
        await audit(
            c,
            s,
            p,
            "checkin.face",
            "seat_assignment",
            sa.id,
            {
                "decision": result.decision,
                "score": result.match_score,
                "liveness": result.liveness_passed,
            },
        )
    await c.bus.publish_rt(
        rt_subject(p.org_id, "room", room.id),
        {"type": "checkin", "seat_label": seat.label, "decision": result.decision},
    )
    return result


class ManualCheckInIn(ApiModel):
    candidate_code: str = Field(max_length=32)
    notes: str = Field(
        min_length=5, max_length=1000, description="Bắt buộc ghi rõ đã đối chiếu giấy tờ gì"
    )


@router.post("/sessions/{session_id}/check-in/manual", response_model=CheckInResult)
async def manual_check_in(
    session_id: uuid.UUID,
    body: ManualCheckInIn,
    p: Principal = Depends(require(Perm.CHECKIN_OPERATE)),
    c: Container = Depends(get_container),
) -> CheckInResult:
    async with c.db.session(p.org_id) as s:
        sa, cand, seat, room = await _locate(s, session_id, body.candidate_code)
        await require_room(s, p, Perm.CHECKIN_OPERATE, room.id, utcnow())
        sa.status = "CHECKED_IN"
        sa.checked_in_at = utcnow()
        s.add(
            CheckIn(
                org_id=p.org_id,
                seat_assignment_id=sa.id,
                method="MANUAL",
                decision="ACCEPTED",
                operator_id=p.user_id,
                notes=body.notes,
            )
        )
        await audit(c, s, p, "checkin.manual", "seat_assignment", sa.id, {"notes": body.notes})
        return CheckInResult(
            decision="ACCEPTED",
            candidate_code=cand.code,
            candidate_name=await candidate_name(c, s, cand),
            room_code=room.code,
            seat_label=seat.label,
            reasons=["Xác thực thủ công bằng giấy tờ"],
        )


class AbsenceIn(ApiModel):
    notes: str | None = Field(default=None, max_length=500)


async def _assignment_room(
    s: Any, seat_assignment_id: uuid.UUID
) -> tuple[SeatAssignment, uuid.UUID]:
    sa = found(await s.get(SeatAssignment, seat_assignment_id), "Phân chỗ")
    alloc = found(await s.get(RoomAllocation, sa.room_allocation_id), "Phòng thi")
    return sa, alloc.room_id


@router.post("/seat-assignments/{seat_assignment_id}/absence/start", status_code=201)
async def absence_start(
    seat_assignment_id: uuid.UUID,
    body: AbsenceIn,
    p: Principal = Depends(require(Perm.ALERT_HANDLE)),
    c: Container = Depends(get_container),
) -> dict[str, str]:
    """Giám thị cho phép thí sinh ra ngoài → Edge tạm tắt cảnh báo vắng mặt của ghế này."""
    async with c.db.session(p.org_id) as s:
        sa, room_id = await _assignment_room(s, seat_assignment_id)
        await require_room(s, p, Perm.ALERT_HANDLE, room_id, utcnow())
        open_ = await s.scalar(
            select(PermittedAbsence).where(
                PermittedAbsence.seat_assignment_id == sa.id, PermittedAbsence.ended_at.is_(None)
            )
        )
        if open_:
            return {"id": str(open_.id)}
        pa = PermittedAbsence(
            org_id=p.org_id,
            seat_assignment_id=sa.id,
            granted_by=p.user_id or uuid.UUID(int=0),
            started_at=utcnow(),
            notes=body.notes,
        )
        s.add(pa)
        await s.flush()
        await audit(c, s, p, "absence.started", "seat_assignment", sa.id, {"notes": body.notes})
    await c.bus.publish_rt(
        rt_subject(p.org_id, "room", room_id),
        {"type": "absence.started", "seat_assignment_id": str(seat_assignment_id)},
    )
    return {"id": str(pa.id)}


@router.post("/seat-assignments/{seat_assignment_id}/absence/end")
async def absence_end(
    seat_assignment_id: uuid.UUID,
    p: Principal = Depends(require(Perm.ALERT_HANDLE)),
    c: Container = Depends(get_container),
) -> dict[str, Any]:
    """Thí sinh quay lại → Edge yêu cầu xác thực lại khuôn mặt (chống tráo người)."""
    async with c.db.session(p.org_id) as s:
        sa, room_id = await _assignment_room(s, seat_assignment_id)
        await require_room(s, p, Perm.ALERT_HANDLE, room_id, utcnow())
        pa = found(
            await s.scalar(
                select(PermittedAbsence).where(
                    PermittedAbsence.seat_assignment_id == sa.id,
                    PermittedAbsence.ended_at.is_(None),
                )
            ),
            "Lượt vắng có phép",
        )
        pa.ended_at = utcnow()
        minutes = round((pa.ended_at - pa.started_at).total_seconds() / 60, 1)
        await audit(c, s, p, "absence.ended", "seat_assignment", sa.id, {"minutes": minutes})
    await c.bus.publish_rt(
        rt_subject(p.org_id, "room", room_id),
        {"type": "absence.ended", "seat_assignment_id": str(seat_assignment_id), "reverify": True},
    )
    return {"minutes": minutes, "reverify_required": True}
