"""Telemetry từ ứng dụng thi (CBT/Remote, Lớp L5): chuyển tín hiệu số thành sự kiện V13/V14.

Thí sinh nhận "token phiên thi" khi check-in thành công trên máy thi; Exam Client gửi các sự kiện
(rời toàn màn hình, chuyển tab, dán khối văn bản lớn, có thêm màn hình, DevTools…). Chỉ gửi SIÊU
DỮ LIỆU — không chụp nội dung bài làm. Mỗi sự kiện vi phạm được nhập vào cùng luồng vụ việc.
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any, Literal

from argus_contracts import Behavior, DetectionEvent, EventBatch, EventState
from argus_contracts.ids import uuid7
from fastapi import APIRouter, Depends, Request
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy import select

from argus_api.container import Container
from argus_api.db.models import EdgeNode, Room, RoomAllocation, SeatAssignment, Telemetry
from argus_api.deps import get_container, require
from argus_api.errors import Unauthorized, Unprocessable
from argus_api.modules.common import audit, found, utcnow
from argus_api.security.authz import Perm, Principal
from argus_api.services.ingest import ingest_batch

router = APIRouter(prefix="/api/v1", tags=["Ứng dụng thi (CBT/Remote)"])

TelemetryKind = Literal[
    "fullscreen_exit",
    "visibility_hidden",
    "window_blur",
    "paste_large",
    "copy",
    "multi_screen",
    "devtools_open",
    "print_screen",
    "context_menu",
    "keystroke_profile",
    "heartbeat",
    "camera_lost",
]
#: (hành vi, độ tin cậy, log_lr) cho từng loại tín hiệu vi phạm
RULES: dict[str, tuple[Behavior, float, float]] = {
    "fullscreen_exit": (Behavior.V13_DIGITAL_VIOLATION, 0.7, 1.5),
    "visibility_hidden": (Behavior.V13_DIGITAL_VIOLATION, 0.75, 1.8),
    "window_blur": (Behavior.V13_DIGITAL_VIOLATION, 0.55, 1.0),
    "paste_large": (Behavior.V13_DIGITAL_VIOLATION, 0.85, 2.5),
    "multi_screen": (Behavior.V13_DIGITAL_VIOLATION, 0.9, 2.8),
    "devtools_open": (Behavior.V13_DIGITAL_VIOLATION, 0.9, 3.0),
    "print_screen": (Behavior.V12_PHOTO_OF_EXAM, 0.8, 2.5),
    "camera_lost": (Behavior.V16_CAMERA_TAMPER, 0.6, 1.5),
}


class CandidateTokenIn(BaseModel):
    seat_assignment_id: uuid.UUID


@router.post("/sessions/{session_id}/candidate-token")
async def candidate_token(
    session_id: uuid.UUID,
    body: CandidateTokenIn,
    p: Principal = Depends(require(Perm.CHECKIN_OPERATE)),
    c: Container = Depends(get_container),
) -> dict[str, Any]:
    async with c.db.session(p.org_id) as s:
        sa = found(await s.get(SeatAssignment, body.seat_assignment_id), "Phân chỗ")
        if sa.session_id != session_id or sa.status != "CHECKED_IN":
            raise Unprocessable("Thí sinh chưa check-in thành công cho ca thi này")
        token = c.tokens._issue(
            "candidate",
            {
                "sub": str(sa.candidate_id),
                "org": str(p.org_id),
                "ses": str(session_id),
                "sa": str(sa.id),
            },
        )
        await audit(c, s, p, "candidate.exam_token_issued", "seat_assignment", sa.id)
        return {"token": token, "expires_in": 3600 * 4}


class TelemetryEvent(BaseModel):
    kind: TelemetryKind
    at: AwareDatetime
    duration_ms: int | None = Field(default=None, ge=0, le=86_400_000)
    data: dict[str, Any] = Field(default_factory=dict)


class TelemetryBatch(BaseModel):
    events: list[TelemetryEvent] = Field(min_length=1, max_length=200)


@router.post("/telemetry")
async def post_telemetry(
    batch: TelemetryBatch, request: Request, c: Container = Depends(get_container)
) -> dict[str, int]:
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer "):
        raise Unauthorized("Thiếu token phiên thi")
    claims = c.tokens.decode(header.split(" ", 1)[1], "candidate")
    org_id, session_id, sa_id = (
        uuid.UUID(claims["org"]),
        uuid.UUID(claims["ses"]),
        uuid.UUID(claims["sa"]),
    )
    ok, _ = await c.limiter.hit("telemetry", str(sa_id), limit=600, window_s=60)
    if not ok:
        raise Unprocessable("Quá nhiều sự kiện")
    async with c.db.session(org_id) as s:
        sa = found(await s.get(SeatAssignment, sa_id), "Phân chỗ")
        alloc = found(await s.get(RoomAllocation, sa.room_allocation_id), "Phòng thi")
        room = found(await s.get(Room, alloc.room_id), "Phòng")
        for ev in batch.events:
            s.add(
                Telemetry(
                    org_id=org_id,
                    session_id=session_id,
                    candidate_id=sa.candidate_id,
                    kind=ev.kind,
                    at=ev.at,
                    data={**ev.data, "duration_ms": ev.duration_ms},
                )
            )
        detections = []
        for ev in batch.events:
            rule = RULES.get(ev.kind)
            if rule is None:
                continue
            behavior, conf, llr = rule
            end = ev.at + timedelta(milliseconds=ev.duration_ms or 0)
            detections.append(
                DetectionEvent(
                    event_id=uuid7(),
                    edge_node="exam-client",
                    seq=0,
                    session_id=session_id,
                    room_id=room.id,
                    seat_id=sa.seat_id,
                    candidate_id=sa.candidate_id,
                    behavior=behavior,
                    state=EventState.ENDED,
                    ts_start=ev.at,
                    ts_end=end,
                    confidence=conf,
                    log_lr=llr,
                    features={
                        "source": "exam_client",
                        "kind": ev.kind,
                        "duration_ms": ev.duration_ms or 0,
                    },
                    model_versions={"exam_client": "web-1"},
                )
            )
        accepted = 0
        if detections and room.edge_node_id:
            node = await s.get(EdgeNode, room.edge_node_id)
            if node:
                fixed = [d.model_copy(update={"edge_node": node.name}) for d in detections]
                res = await ingest_batch(
                    s,
                    org_id,
                    node.id,
                    EventBatch(edge_node=node.name, sent_at=utcnow(), events=fixed),
                )
                accepted = res.accepted
                realtime = res.realtime
            else:
                realtime = []
        else:
            realtime = []
    for subject, payload in realtime:
        await c.bus.publish_rt(subject, payload)
    _ = select
    return {"received": len(batch.events), "violations": len(detections), "accepted": accepted}
