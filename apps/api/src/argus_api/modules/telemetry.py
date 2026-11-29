"""Telemetry từ ứng dụng thi (CBT/Remote, Lớp L5): chuyển tín hiệu số thành sự kiện V13/V14.

Thí sinh nhận "token phiên thi" khi check-in thành công trên máy thi; Exam Client gửi các sự kiện
(rời toàn màn hình, chuyển tab, dán khối văn bản lớn, có thêm màn hình, DevTools…). Chỉ gửi SIÊU
DỮ LIỆU — không chụp nội dung bài làm. Mỗi sự kiện vi phạm được nhập vào cùng luồng vụ việc.
"""

from __future__ import annotations

import json
import math
import uuid
from datetime import timedelta
from typing import Any, Literal

from argus_contracts import Behavior, DetectionEvent, EventBatch, EventState
from argus_contracts.base import ApiModel
from argus_contracts.ids import uuid7
from fastapi import APIRouter, Depends, Request
from pydantic import AwareDatetime, Field, field_validator

from argus_api.container import Container
from argus_api.db.models import ExamSession, Room, RoomAllocation, SeatAssignment, Telemetry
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
    # Webcam tự giám sát (thi từ xa) — phân tích ngay trên máy thí sinh, chỉ gửi kết luận
    "no_face",
    "multiple_faces",
    "gaze_away",
    # Tác tử kiểm tra máy thi (native)
    "vm_detected",
    "remote_desktop",
    "blacklisted_process",
    "screen_capture",
    "second_voice",
]
MAX_DATA_KEYS = 24
TOKEN_GRACE = timedelta(minutes=30)
MAX_DATA_BYTES = 2048


class CandidateTokenIn(ApiModel):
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
        sess = found(await s.get(ExamSession, session_id), "Ca thi")
        if sess.status in ("ENDED", "SEALED", "CANCELLED"):
            raise Unprocessable("Ca thi đã kết thúc — không cấp đường dẫn vào thi")
        # Hiệu lực đến hết ca + 30 phút (nộp bài trễ do mất mạng, gửi nốt telemetry), trong [15 phút, 8 giờ]
        ttl = int((sess.ends_at + TOKEN_GRACE - utcnow()).total_seconds())
        ttl = max(15 * 60, min(8 * 3600, ttl))
        token = c.tokens._issue(
            "candidate",
            {
                "sub": str(sa.candidate_id),
                "org": str(p.org_id),
                "ses": str(session_id),
                "sa": str(sa.id),
            },
            ttl_s=ttl,
        )
        await audit(
            c, s, p, "candidate.exam_token_issued", "seat_assignment", sa.id, {"ttl_s": ttl}
        )
        return {"token": token, "expires_in": ttl}


class TelemetryEvent(ApiModel):
    kind: TelemetryKind
    at: AwareDatetime
    duration_ms: int | None = Field(default=None, ge=0, le=86_400_000)
    data: dict[str, Any] = Field(default_factory=dict)

    @field_validator("data")
    @classmethod
    def _small_flat_metadata(cls, v: dict[str, Any]) -> dict[str, Any]:
        """Chỉ nhận siêu dữ liệu nhỏ, phẳng (không nội dung bài làm, không ảnh) — chặn lạm dụng lưu trữ."""
        if len(v) > MAX_DATA_KEYS:
            raise ValueError(f"data tối đa {MAX_DATA_KEYS} khóa")
        for key, val in v.items():
            if len(key) > 48:
                raise ValueError("Tên khóa quá dài")
            if isinstance(val, float) and not math.isfinite(val):
                raise ValueError("Giá trị số không hữu hạn")
            if not isinstance(val, (str, int, float, bool)) and val is not None:
                raise ValueError("data chỉ chứa giá trị đơn (chuỗi/số/logic)")
        if len(json.dumps(v, ensure_ascii=False).encode()) > MAX_DATA_BYTES:
            raise ValueError(f"data tối đa {MAX_DATA_BYTES} byte")
        return v


class TelemetryBatch(ApiModel):
    events: list[TelemetryEvent] = Field(min_length=1, max_length=200)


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
    "multiple_faces": (Behavior.V03_EXTRA_PERSON, 0.8, 2.5),
    "gaze_away": (Behavior.V08_LOOKING_AT_NEIGHBOR, 0.6, 1.0),
    "vm_detected": (Behavior.V13_DIGITAL_VIOLATION, 0.9, 3.0),
    "remote_desktop": (Behavior.V13_DIGITAL_VIOLATION, 0.95, 3.5),
    "blacklisted_process": (Behavior.V13_DIGITAL_VIOLATION, 0.85, 2.5),
    "screen_capture": (Behavior.V12_PHOTO_OF_EXAM, 0.85, 2.5),
    "second_voice": (Behavior.V15_SECOND_VOICE, 0.7, 2.0),
}
NO_FACE_MIN_MS = 8_000  # vắng mặt trước webcam ≥ 8 s mới tính (như absence_grace_s)
KEYSTROKE_ANOMALY_MIN = 0.8  # điểm bất thường nhịp gõ (0..1) do máy thi tính so với hồ sơ đầu ca


def _rule(ev: TelemetryEvent) -> tuple[Behavior, float, float] | None:
    """Quy tắc cố định + quy tắc phụ thuộc dữ liệu (vắng mặt đủ lâu, nhịp gõ bất thường)."""
    if ev.kind == "no_face":
        return (
            (Behavior.V02_ABSENCE, 0.75, 2.0) if (ev.duration_ms or 0) >= NO_FACE_MIN_MS else None
        )
    if ev.kind == "keystroke_profile":
        raw = ev.data.get("anomaly", 0.0)
        score = float(raw) if isinstance(raw, (int, float)) and not isinstance(raw, bool) else 0.0
        score = min(1.0, max(0.0, score))
        return (
            (Behavior.V14_KEYSTROKE_ANOMALY, min(0.99, score), 2.0)
            if score >= KEYSTROKE_ANOMALY_MIN
            else None
        )
    return RULES.get(ev.kind)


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
            rule = _rule(ev)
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
                    # Sự kiện số là tức thời: ACTIVE kèm ts_end ⇒ mở/gộp vụ việc ngay (ENDED đơn lẻ
                    # không mở được vụ việc mới)
                    state=EventState.ACTIVE,
                    ts_start=ev.at,
                    ts_end=end,
                    confidence=conf,
                    log_lr=llr,
                    features={
                        **{k: v for k, v in ev.data.items() if isinstance(v, (int, float, bool))},
                        "source": str(ev.data.get("source", "exam_client"))[:32],
                        "kind": ev.kind,
                        "duration_ms": ev.duration_ms or 0,
                    },
                    model_versions={
                        "exam_client": str(ev.data.get("client_version", "web-1"))[:32]
                    },
                )
            )
        accepted = 0
        realtime: list[tuple[str, dict[str, Any]]] = []
        if detections:
            # Nguồn nội bộ đã xác thực bằng token phiên thi: phòng hợp lệ là phòng của chính thí sinh,
            # không phụ thuộc Edge (thi từ xa không có Edge)
            res = await ingest_batch(
                s,
                org_id,
                None,
                EventBatch(edge_node="exam-client", sent_at=utcnow(), events=detections),
                trusted_rooms={room.id},
            )
            accepted, realtime = res.accepted, res.realtime
    for subject, payload in realtime:
        await c.bus.publish_rt(subject, payload)
    return {"received": len(batch.events), "violations": len(detections), "accepted": accepted}
