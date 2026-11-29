"""Vụ việc: hàng đợi ưu tiên, xử lý tại chỗ, đồng xác nhận, hội đồng kết luận, khiếu nại, biên bản (F4, F5).

Nguyên tắc (Phần VI.3):
- AI chỉ mở vụ việc; mọi kết luận do con người — có ghi chú và bằng chứng.
- Vụ CRITICAL cần HAI người khác nhau xác nhận (nguyên tắc bốn mắt), ít nhất một người có quyền đồng ký.
- Người kết luận (DECIDE) không được xử lý khiếu nại của chính vụ đó.
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Any, Literal

from argus_contracts import BEHAVIOR_META, Behavior, IncidentStatus, Severity
from argus_contracts.base import ApiModel
from argus_contracts.ids import uuid7
from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import Response
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from argus_api.container import Container
from argus_api.db.models import (
    Appeal,
    AppUser,
    Candidate,
    DetectionEventRow,
    Device,
    Evidence,
    Exam,
    ExamSession,
    Incident,
    IncidentEvent,
    Organization,
    Review,
    Room,
    Seal,
    SignalMinuteRow,
)
from argus_api.deps import get_container, require
from argus_api.domain.incidents import priority
from argus_api.domain.state_machines import INCIDENT_ACTIVE, next_incident_status
from argus_api.errors import Forbidden, Unprocessable
from argus_api.modules.common import audit, candidate_name, found, utcnow
from argus_api.security.authz import Perm, Principal
from argus_api.services.access import accessible_rooms, require_room
from argus_api.services.bus import rt_subject
from argus_api.services.ingest import incident_payload
from argus_api.services.outbox import enqueue
from argus_api.services.pdf import MinutesData, render_minutes

router = APIRouter(prefix="/api/v1/incidents", tags=["Vụ việc"])


class ReviewOut(ApiModel):
    id: uuid.UUID
    reviewer_id: uuid.UUID
    reviewer_name: str | None
    stage: str
    decision: str
    reason_code: str | None
    notes: str | None
    created_at: datetime


class EvidenceBrief(ApiModel):
    id: uuid.UUID
    kind: str
    mime: str
    sha256: str | None
    size: int | None
    status: str
    source: str
    captured_from: datetime | None
    captured_to: datetime | None
    camera_id: str | None
    #: Tên và vị trí camera (phát lại đồng bộ nhiều góc quay — P3.4); None với ảnh giám thị chụp
    camera_name: str | None = None
    camera_role: str | None = None


async def _evidence_briefs(s: AsyncSession, evid: Sequence[Evidence]) -> list[EvidenceBrief]:
    """Bằng chứng kèm tên/vị trí camera — Console xếp các góc quay cạnh nhau và phát đồng bộ."""
    ids: set[uuid.UUID] = set()
    for e in evid:
        try:
            ids.add(uuid.UUID(e.camera_id or ""))
        except ValueError:
            continue
    cams = (
        {str(d.id): d for d in (await s.scalars(select(Device).where(Device.id.in_(ids)))).all()}
        if ids
        else {}
    )
    out = []
    for e in evid:
        b = EvidenceBrief.model_validate(e, from_attributes=True)
        cam = cams.get(e.camera_id or "")
        if cam is not None:
            b.camera_name, b.camera_role = cam.name, cam.role
        out.append(b)
    return out


class IncidentOut(ApiModel):
    id: uuid.UUID
    session_id: uuid.UUID
    room_id: uuid.UUID
    room_code: str | None = None
    seat_id: uuid.UUID | None
    seat_label: str | None
    candidate_id: uuid.UUID | None
    candidate_code: str | None = None
    candidate_name: str | None = None
    family: str
    behaviors: list[str]
    behaviors_vi: list[str]
    severity: str
    status: str
    p_cheat: float
    max_confidence: float
    event_count: int
    opened_at: datetime
    last_event_at: datetime
    priority: float
    escalated_at: datetime | None
    confirmed_at: datetime | None
    decided_at: datetime | None
    closed_at: datetime | None
    sanction: str | None


class IncidentDetail(IncidentOut):
    explanation: dict[str, Any]
    events: list[dict[str, Any]]
    evidence: list[EvidenceBrief]
    reviews: list[ReviewOut]
    appeals: list[dict[str, Any]]
    session_code: str | None = None
    exam_name: str | None = None


def _vi(behaviors: list[str]) -> list[str]:
    return [BEHAVIOR_META[Behavior(b)].name_vi for b in behaviors if b in Behavior.__members__]


async def _out(
    c: Container, s: AsyncSession, inc: Incident, now: datetime, cache: dict[Any, Any]
) -> IncidentOut:
    room = cache.get(("room", inc.room_id)) or await s.get(Room, inc.room_id)
    cache[("room", inc.room_id)] = room
    code = name = None
    if inc.candidate_id:
        cand = await s.get(Candidate, inc.candidate_id)
        if cand:
            code, name = cand.code, await candidate_name(c, s, cand)
    return IncidentOut(
        id=inc.id,
        session_id=inc.session_id,
        room_id=inc.room_id,
        room_code=room.code if room else None,
        seat_id=inc.seat_id,
        seat_label=inc.seat_label,
        candidate_id=inc.candidate_id,
        candidate_code=code,
        candidate_name=name,
        family=inc.family,
        behaviors=list(inc.behaviors),
        behaviors_vi=_vi(list(inc.behaviors)),
        severity=inc.severity,
        status=inc.status,
        p_cheat=round(inc.p_cheat, 4),
        max_confidence=round(inc.max_confidence, 4),
        event_count=inc.event_count,
        opened_at=inc.opened_at,
        last_event_at=inc.last_event_at,
        priority=round(priority(Severity(inc.severity), inc.p_cheat, inc.opened_at, now), 4)
        if inc.status in [x.value for x in INCIDENT_ACTIVE]
        else 0.0,
        escalated_at=inc.escalated_at,
        confirmed_at=inc.confirmed_at,
        decided_at=inc.decided_at,
        closed_at=inc.closed_at,
        sanction=inc.sanction,
    )


async def _scoped_rooms(s: AsyncSession, p: Principal) -> set[uuid.UUID] | None:
    if p.org_wide(Perm.INCIDENT_READ):
        return None
    return await accessible_rooms(s, p, Perm.INCIDENT_READ, utcnow())


@router.get("", response_model=list[IncidentOut])
async def list_incidents(
    session_id: uuid.UUID | None = None,
    room_id: uuid.UUID | None = None,
    status: list[IncidentStatus] | None = Query(default=None),
    severity: Severity | None = None,
    active_only: bool = False,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    p: Principal = Depends(require(Perm.INCIDENT_READ)),
    c: Container = Depends(get_container),
) -> Any:
    now = utcnow()
    async with c.db.session(p.org_id) as s:
        q = select(Incident)
        rooms = await _scoped_rooms(s, p)
        if rooms is not None:
            q = q.where(Incident.room_id.in_(rooms or {uuid.UUID(int=0)}))
        if session_id:
            q = q.where(Incident.session_id == session_id)
        if room_id:
            q = q.where(Incident.room_id == room_id)
        if status:
            q = q.where(Incident.status.in_([x.value for x in status]))
        if active_only:
            q = q.where(Incident.status.in_([x.value for x in INCIDENT_ACTIVE]))
        if severity:
            q = q.where(Incident.severity == severity.value)
        rows = (
            await s.scalars(q.order_by(Incident.opened_at.desc()).offset(offset).limit(limit))
        ).all()
        cache: dict[Any, Any] = {}
        out = [await _out(c, s, inc, now, cache) for inc in rows]
        if active_only:
            out.sort(key=lambda o: o.priority, reverse=True)
        return out


@router.get("/queue", response_model=list[IncidentOut])
async def triage_queue(
    session_id: uuid.UUID | None = None,
    p: Principal = Depends(require(Perm.ALERT_HANDLE)),
    c: Container = Depends(get_container),
) -> Any:
    """Hàng đợi xử lý: vụ việc đang mở sắp theo ưu tiên = w_mức × P × e^(−tuổi/τ) + thưởng chờ."""
    return await list_incidents(
        session_id=session_id,
        room_id=None,
        status=None,
        severity=None,
        active_only=True,
        limit=200,
        offset=0,
        p=p,
        c=c,
    )


async def _load(
    s: AsyncSession, p: Principal, incident_id: uuid.UUID, perm: Perm, lock: bool = False
) -> Incident:
    q = select(Incident).where(Incident.id == incident_id)
    if lock:
        q = q.with_for_update()
    inc = found(await s.scalar(q), "Vụ việc")
    if not p.org_wide(perm):
        await require_room(s, p, perm, inc.room_id, utcnow())
    return inc


@router.get("/{incident_id}", response_model=IncidentDetail)
async def get_incident(
    incident_id: uuid.UUID,
    p: Principal = Depends(require(Perm.INCIDENT_READ)),
    c: Container = Depends(get_container),
) -> Any:
    now = utcnow()
    async with c.db.session(p.org_id) as s:
        inc = await _load(s, p, incident_id, Perm.INCIDENT_READ)
        base = await _out(c, s, inc, now, {})
        links = (
            await s.scalars(
                select(IncidentEvent)
                .where(IncidentEvent.incident_id == inc.id)
                .order_by(IncidentEvent.ts_start)
            )
        ).all()
        events = []
        if links:
            rows = (
                await s.scalars(
                    select(DetectionEventRow)
                    .where(DetectionEventRow.event_id.in_([x.event_id for x in links]))
                    .order_by(DetectionEventRow.ts_start)
                )
            ).all()
            events = [
                {
                    "event_id": str(r.event_id),
                    "behavior": r.behavior,
                    "behavior_vi": _vi([r.behavior])[0] if _vi([r.behavior]) else r.behavior,
                    "state": r.state,
                    "ts_start": r.ts_start,
                    "ts_end": r.ts_end,
                    "confidence": r.confidence,
                    "log_lr": r.log_lr,
                    "p_candidate": r.p_candidate,
                    "features": r.features,
                    "track_id": r.track_id,
                }
                for r in rows
            ]
        evid = (
            await s.scalars(
                select(Evidence)
                .where(Evidence.incident_id == inc.id)
                .order_by(Evidence.captured_from)
            )
        ).all()
        reviews = (
            await s.execute(
                select(Review, AppUser)
                .join(AppUser, AppUser.id == Review.reviewer_id)
                .where(Review.incident_id == inc.id)
                .order_by(Review.created_at)
            )
        ).all()
        appeals = (
            await s.scalars(
                select(Appeal).where(Appeal.incident_id == inc.id).order_by(Appeal.submitted_at)
            )
        ).all()
        sess = await s.get(ExamSession, inc.session_id)
        exam = await s.get(Exam, sess.exam_id) if sess else None
        await audit(c, s, p, "incident.viewed", "incident", inc.id)
        return IncidentDetail(
            **base.model_dump(),
            explanation=inc.explanation,
            events=events,
            evidence=await _evidence_briefs(s, evid),
            reviews=[
                ReviewOut(
                    id=r.id,
                    reviewer_id=r.reviewer_id,
                    reviewer_name=u.full_name,
                    stage=r.stage,
                    decision=r.decision,
                    reason_code=r.reason_code,
                    notes=r.notes,
                    created_at=r.created_at,
                )
                for r, u in reviews
            ],
            appeals=[
                {
                    "id": str(a.id),
                    "status": a.status,
                    "text": a.text,
                    "submitted_at": a.submitted_at,
                    "decided_at": a.decided_at,
                    "decision_notes": a.decision_notes,
                }
                for a in appeals
            ],
            session_code=sess.code if sess else None,
            exam_name=exam.name if exam else None,
        )


class ActionIn(ApiModel):
    action: Literal["acknowledge", "confirm", "dismiss", "escalate"]
    notes: str | None = Field(default=None, max_length=2000)
    reason_code: str | None = Field(default=None, max_length=64)
    witnessed: bool = Field(False, description="Giám thị đã tận mắt chứng kiến tại chỗ")


@router.post("/{incident_id}/actions", response_model=IncidentOut)
async def act(
    incident_id: uuid.UUID,
    body: ActionIn,
    p: Principal = Depends(require(Perm.ALERT_HANDLE)),
    c: Container = Depends(get_container),
) -> Any:
    now = utcnow()
    async with c.db.session(p.org_id) as s:
        inc = await _load(s, p, incident_id, Perm.ALERT_HANDLE, lock=True)
        current = IncidentStatus(inc.status)
        stage = "FLOOR"
        if body.action in ("confirm", "dismiss") and not (
            body.notes and len(body.notes.strip()) >= 5
        ):
            raise Unprocessable("Phải ghi chú lý do (≥ 5 ký tự) khi xác nhận hoặc bác bỏ")
        if body.action == "confirm":
            evid = await s.scalar(
                select(func.count())
                .select_from(Evidence)
                .where(Evidence.incident_id == inc.id, Evidence.status == "VERIFIED")
            )
            if not evid and not body.witnessed:
                raise Unprocessable(
                    "Cần ít nhất một bằng chứng đã xác minh toàn vẹn, hoặc xác nhận đã chứng kiến trực tiếp"
                )
            if inc.severity == Severity.CRITICAL.value:
                # Nguyên tắc bốn mắt: lần xác nhận CUỐI phải do người có quyền đồng ký,
                # và phải khác người đã xác nhận trước đó.
                prior = set(
                    (
                        await s.scalars(
                            select(Review.reviewer_id).where(
                                Review.incident_id == inc.id, Review.decision == "CONFIRM"
                            )
                        )
                    ).all()
                )
                if not (prior - {p.user_id}) or not p.has(Perm.INCIDENT_COSIGN):
                    if current is not IncidentStatus.ESCALATED:
                        inc.status = next_incident_status(current, "escalate").value
                        inc.escalated_at = now
                    s.add(
                        Review(
                            org_id=p.org_id,
                            incident_id=inc.id,
                            reviewer_id=p.user_id,
                            stage="FLOOR",
                            decision="CONFIRM",
                            reason_code=body.reason_code,
                            notes=body.notes,
                        )
                    )
                    await audit(
                        c,
                        s,
                        p,
                        "incident.confirm_pending_cosign",
                        "incident",
                        inc.id,
                        {"notes": body.notes, "witnessed": body.witnessed},
                    )
                    payload = incident_payload(inc)
                    enqueue(s, p.org_id, "incident.updated", {"incident": payload})
                    out = await _out(c, s, inc, now, {})
                    await _notify(c, p, inc, payload)
                    return out
                stage = "CO_SIGN"
        new_status = next_incident_status(current, body.action)
        inc.status = new_status.value
        if body.action == "acknowledge":
            inc.acknowledged_by, inc.acknowledged_at = p.user_id, now
        elif body.action == "escalate":
            inc.escalated_at = now
        elif body.action == "confirm":
            inc.confirmed_at = now
        s.add(
            Review(
                org_id=p.org_id,
                incident_id=inc.id,
                reviewer_id=p.user_id,
                stage=stage,
                decision=body.action.upper(),
                reason_code=body.reason_code,
                notes=body.notes,
            )
        )
        await audit(
            c,
            s,
            p,
            f"incident.{body.action}",
            "incident",
            inc.id,
            {"notes": body.notes, "witnessed": body.witnessed},
        )
        payload = incident_payload(inc)
        enqueue(s, p.org_id, "incident.updated", {"incident": payload})
        out = await _out(c, s, inc, now, {})
    await _notify(c, p, inc, payload)
    return out


async def _notify(c: Container, p: Principal, inc: Incident, payload: dict[str, Any]) -> None:
    msg = {"type": "incident.updated", "incident": payload}
    await c.bus.publish_rt(rt_subject(p.org_id, "room", inc.room_id), msg)
    await c.bus.publish_rt(rt_subject(p.org_id, "alerts"), msg)


@router.post("/{incident_id}/photos", response_model=EvidenceBrief, status_code=201)
async def upload_photo(
    incident_id: uuid.UUID,
    image: UploadFile = File(...),
    p: Principal = Depends(require(Perm.ALERT_HANDLE)),
    c: Container = Depends(get_container),
) -> Any:
    """Ảnh hiện trường do giám thị chụp (PWA) — băm SHA-256 ngay khi nhận, gắn vào vụ việc."""
    data = await image.read()
    if not data or len(data) > 10 * 1024 * 1024:
        raise Unprocessable("Ảnh rỗng hoặc quá lớn (tối đa 10 MB)")
    if not (
        data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n" or data[8:12] == b"WEBP"
    ):
        raise Unprocessable("Chỉ chấp nhận ảnh JPEG/PNG/WebP")
    async with c.db.session(p.org_id) as s:
        inc = await _load(s, p, incident_id, Perm.ALERT_HANDLE)
        eid = uuid7()
        key = f"org/{p.org_id}/session/{inc.session_id}/photo/{eid}.jpg"
        digest = await c.storage.put_bytes(key, data, image.content_type or "image/jpeg")
        now = utcnow()
        ev = Evidence(
            id=eid,
            org_id=p.org_id,
            session_id=inc.session_id,
            incident_id=inc.id,
            kind="photo",
            storage_key=key,
            sha256=digest,
            size=len(data),
            mime=image.content_type or "image/jpeg",
            captured_from=now,
            captured_to=now,
            status="VERIFIED",
            source="proctor",
            uploaded_at=now,
            verified_at=now,
            created_by=p.actor_id,
        )
        s.add(ev)
        await audit(c, s, p, "evidence.photo_added", "incident", inc.id, {"sha256": digest})
        return EvidenceBrief.model_validate(ev, from_attributes=True)


class DecisionIn(ApiModel):
    sanction: str = Field(
        min_length=3,
        max_length=500,
        description="Hình thức xử lý theo quy chế, do hội đồng quyết định",
    )
    notes: str | None = Field(default=None, max_length=2000)


@router.post("/{incident_id}/decision", response_model=IncidentOut)
async def decide(
    incident_id: uuid.UUID,
    body: DecisionIn,
    p: Principal = Depends(require(Perm.INCIDENT_DECIDE)),
    c: Container = Depends(get_container),
) -> Any:
    async with c.db.session(p.org_id) as s:
        inc = found(
            await s.scalar(select(Incident).where(Incident.id == incident_id).with_for_update()),
            "Vụ việc",
        )
        inc.status = next_incident_status(IncidentStatus(inc.status), "decide").value
        inc.sanction, inc.decided_at = body.sanction, utcnow()
        s.add(
            Review(
                org_id=p.org_id,
                incident_id=inc.id,
                reviewer_id=p.user_id,
                stage="BOARD",
                decision="DECIDE",
                notes=body.notes,
            )
        )
        await audit(c, s, p, "incident.decided", "incident", inc.id, {"sanction": body.sanction})
        enqueue(s, p.org_id, "incident.decided", {"incident": incident_payload(inc)})
        return await _out(c, s, inc, utcnow(), {})


class AppealIn(ApiModel):
    text: str = Field(min_length=10, max_length=5000)


@router.post("/{incident_id}/appeals", status_code=201)
async def submit_appeal(
    incident_id: uuid.UUID,
    body: AppealIn,
    p: Principal = Depends(require(Perm.INCIDENT_READ)),
    c: Container = Depends(get_container),
) -> dict[str, str]:
    """Ghi nhận khiếu nại (cán bộ tiếp nhận thay thí sinh; cổng thí sinh dùng cùng nghiệp vụ)."""
    async with c.db.session(p.org_id) as s:
        inc = found(
            await s.scalar(select(Incident).where(Incident.id == incident_id).with_for_update()),
            "Vụ việc",
        )
        inc.status = next_incident_status(IncidentStatus(inc.status), "appeal").value
        ap = Appeal(
            org_id=p.org_id,
            incident_id=inc.id,
            submitted_at=utcnow(),
            text=body.text,
            submitted_by=p.user_id,
        )
        s.add(ap)
        await s.flush()
        await audit(c, s, p, "incident.appealed", "incident", inc.id)
        return {"appeal_id": str(ap.id)}


class AppealDecisionIn(ApiModel):
    decision: Literal["UPHOLD", "OVERTURN"]
    notes: str = Field(min_length=5, max_length=2000)


@router.post("/{incident_id}/appeals/{appeal_id}/decision", response_model=IncidentOut)
async def decide_appeal(
    incident_id: uuid.UUID,
    appeal_id: uuid.UUID,
    body: AppealDecisionIn,
    p: Principal = Depends(require(Perm.APPEAL_DECIDE)),
    c: Container = Depends(get_container),
) -> Any:
    async with c.db.session(p.org_id) as s:
        inc = found(
            await s.scalar(select(Incident).where(Incident.id == incident_id).with_for_update()),
            "Vụ việc",
        )
        ap = found(await s.get(Appeal, appeal_id), "Khiếu nại")
        deciders = set(
            (
                await s.scalars(
                    select(Review.reviewer_id).where(
                        Review.incident_id == inc.id, Review.decision == "DECIDE"
                    )
                )
            ).all()
        )
        if p.user_id in deciders:
            raise Forbidden(
                "Người đã kết luận vụ việc không được giải quyết khiếu nại của chính vụ đó"
            )
        action = "uphold" if body.decision == "UPHOLD" else "overturn"
        inc.status = next_incident_status(IncidentStatus(inc.status), action).value
        ap.status = "UPHELD" if body.decision == "UPHOLD" else "OVERTURNED"
        ap.decided_by, ap.decided_at, ap.decision_notes = p.user_id, utcnow(), body.notes
        if body.decision == "OVERTURN":
            inc.sanction = None
        s.add(
            Review(
                org_id=p.org_id,
                incident_id=inc.id,
                reviewer_id=p.user_id,
                stage="APPEAL",
                decision=body.decision,
                notes=body.notes,
            )
        )
        await audit(c, s, p, f"appeal.{action}", "incident", inc.id, {"appeal_id": str(appeal_id)})
        return await _out(c, s, inc, utcnow(), {})


class SignalPoint(ApiModel):
    minute: datetime
    present_ratio: float
    attention_off_ratio: float
    max_p: float
    events: int


class SignalLanes(ApiModel):
    candidate_id: uuid.UUID | None
    session_id: uuid.UUID
    points: list[SignalPoint]


@router.get("/{incident_id}/signals", response_model=SignalLanes)
async def incident_signals(
    incident_id: uuid.UUID,
    p: Principal = Depends(require(Perm.INCIDENT_READ)),
    c: Container = Depends(get_container),
) -> Any:
    """Làn tín hiệu theo phút của thí sinh trong vụ việc, cả ca thi (P3.3).

    Chỉ mức tổng hợp mỗi phút (có mặt, lệch chú ý, xác suất cao nhất, số sự kiện) — Core không lưu khung hình.
    Quyền như xem vụ việc (ABAC theo phòng/khung giờ): xem được vụ việc thì mới xem được tín hiệu của thí sinh đó.
    """
    async with c.db.session(p.org_id) as s:
        inc = await _load(s, p, incident_id, Perm.INCIDENT_READ)
        if inc.candidate_id is None:  # vụ việc toàn phòng
            return {"candidate_id": None, "session_id": inc.session_id, "points": []}
        rows = (
            await s.scalars(
                select(SignalMinuteRow)
                .where(
                    SignalMinuteRow.session_id == inc.session_id,
                    SignalMinuteRow.candidate_id == inc.candidate_id,
                )
                .order_by(SignalMinuteRow.minute)
                .limit(24 * 60)
            )
        ).all()
        return {
            "candidate_id": inc.candidate_id,
            "session_id": inc.session_id,
            "points": [
                {
                    "minute": r.minute,
                    "present_ratio": float(r.metrics.get("present_ratio", 0.0)),
                    "attention_off_ratio": float(r.metrics.get("attention_off_ratio", 0.0)),
                    "max_p": float(r.metrics.get("max_p", 0.0)),
                    "events": int(r.metrics.get("events", 0)),
                }
                for r in rows
            ],
        }


@router.get("/{incident_id}/minutes.pdf")
async def minutes_pdf(
    incident_id: uuid.UUID,
    p: Principal = Depends(require(Perm.INCIDENT_READ)),
    c: Container = Depends(get_container),
) -> Response:
    async with c.db.session(p.org_id) as s:
        inc = await _load(s, p, incident_id, Perm.INCIDENT_READ)
        sess = found(await s.get(ExamSession, inc.session_id), "Ca thi")
        exam = found(await s.get(Exam, sess.exam_id), "Kỳ thi")
        org = found(await s.get(Organization, p.org_id), "Tổ chức")
        room = await s.get(Room, inc.room_id)
        cand = await s.get(Candidate, inc.candidate_id) if inc.candidate_id else None
        notes = [
            r.notes
            for r in (
                await s.scalars(
                    select(Review).where(Review.incident_id == inc.id).order_by(Review.created_at)
                )
            ).all()
            if r.notes
        ]
        evid = (await s.scalars(select(Evidence).where(Evidence.incident_id == inc.id))).all()
        seal = await s.scalar(select(Seal).where(Seal.session_id == sess.id))
        pdf = render_minutes(
            MinutesData(
                org_name=org.name,
                exam_name=exam.name,
                session_code=sess.code,
                room_code=room.code if room else "—",
                seat_label=inc.seat_label or "—",
                candidate_code=cand.code if cand else "—",
                candidate_name=await candidate_name(c, s, cand) if cand else "—",
                incident_id=str(inc.id),
                behaviors_vi=_vi(list(inc.behaviors)),
                opened_at=inc.opened_at,
                decided_at=inc.decided_at,
                severity=inc.severity,
                proctor_notes=notes,
                sanction=inc.sanction,
                evidence=[(e.kind, e.sha256 or "—") for e in evid],
                seal_root=seal.merkle_root if seal else None,
                generated_at=utcnow(),
            )
        )
        await audit(
            c,
            s,
            p,
            "incident.minutes_exported",
            "incident",
            inc.id,
            {"sha256": hashlib.sha256(pdf).hexdigest()},
        )
    return Response(
        pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="bien-ban-{incident_id}.pdf"',
            "Cache-Control": "no-store",
        },
    )
