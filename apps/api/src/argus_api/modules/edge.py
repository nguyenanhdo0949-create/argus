"""API cho Edge Agent: kích hoạt, cấu hình ca thi, lô sự kiện, heartbeat, bằng chứng, xác thực khuôn mặt.

Xác thực bằng khóa API riêng của từng Edge (header X-Edge-Key; P6 bổ sung mTLS). Mẫu khuôn mặt
không bao giờ gửi xuống Edge — Edge gửi embedding thăm dò lên để so 1:1 (Phần V.2.g).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any, Literal

import numpy as np
import structlog
from argus_contracts import (
    CameraConfig,
    EdgeHeartbeat,
    EdgeSessionConfig,
    EventBatch,
    PolicyProfile,
    SeatConfig,
    SessionStatus,
    SignalMinute,
)
from argus_contracts.base import ApiModel
from argus_contracts.ids import uuid7
from fastapi import APIRouter, Depends, Request
from pydantic import AwareDatetime, Field, field_validator
from sqlalchemy import and_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from argus_api.container import Container
from argus_api.db.models import (
    Accommodation,
    CameraCalibration,
    Device,
    EdgeNode,
    Evidence,
    ExamSession,
    Organization,
    PermittedAbsence,
    Room,
    RoomAllocation,
    Seat,
    SeatAssignment,
    SignalMinuteRow,
)
from argus_api.deps import client_ip, current_edge, get_container
from argus_api.errors import NotFound, TooManyRequests, Unauthorized, Unprocessable
from argus_api.modules.candidates import load_template
from argus_api.modules.common import found, utcnow
from argus_api.security.authz import Principal
from argus_api.security.edge_ca import CsrRejected, IssuedCert
from argus_api.security.tokens import hash_token, new_api_key
from argus_api.services.bus import rt_subject
from argus_api.services.face import EMBEDDING_DIM, cosine
from argus_api.services.ingest import ingest_batch

router = APIRouter(prefix="/api/v1/edge", tags=["Edge Agent"])
log = structlog.get_logger(__name__)
ACTIVE_STATUSES = [
    s.value
    for s in (
        SessionStatus.SCHEDULED,
        SessionStatus.CHECK_IN,
        SessionStatus.IN_PROGRESS,
        SessionStatus.PAUSED,
        SessionStatus.ENDED,
    )
]


class ActivateIn(ApiModel):
    activation_code: str = Field(min_length=14, max_length=14)
    version: str = Field("0.0.0", max_length=32)
    #: CSR (PEM) của khóa riêng EC do Edge tự sinh — bắt buộc khi Core chạy edge_mtls="required"
    csr_pem: str | None = Field(default=None, max_length=8192)


class ActivateOut(ApiModel):
    edge_id: uuid.UUID
    org_id: uuid.UUID
    name: str
    api_key: str
    client_cert_pem: str | None = None
    ca_cert_pem: str | None = None
    cert_not_after: datetime | None = None


class CertRenewIn(ApiModel):
    csr_pem: str = Field(max_length=8192)


class CertOut(ApiModel):
    client_cert_pem: str
    ca_cert_pem: str
    cert_not_after: datetime


async def _issue_edge_cert(c: Container, s: Any, node: EdgeNode, csr_pem: str) -> IssuedCert:
    org = await s.get(Organization, node.org_id)
    try:
        issued = c.edge_ca.issue(
            csr_pem,
            edge_id=node.id,
            org_id=node.org_id,
            org_code=org.code if org else "?",
            days=c.settings.edge_cert_days,
        )
    except CsrRejected as exc:
        raise Unprocessable(str(exc)) from exc
    node.cert_fingerprint, node.cert_serial, node.cert_not_after = (
        issued.fingerprint,
        issued.serial,
        issued.not_after,
    )
    return issued


@router.post("/activate", response_model=ActivateOut)
async def activate(
    body: ActivateIn, request: Request, c: Container = Depends(get_container)
) -> ActivateOut:
    ok, _ = await c.limiter.hit(
        "edge_activate",
        client_ip(request) or "?",
        limit=c.settings.edge_activation_rate_limit,
        window_s=900,
    )
    if not ok:
        raise TooManyRequests("Thử kích hoạt quá nhiều lần")
    async with c.db.session(owner=True) as s:
        node = await s.scalar(
            select(EdgeNode).where(
                EdgeNode.activation_code_hash == hash_token(body.activation_code.upper())
            )
        )
        if (
            node is None
            or node.status != "PENDING"
            or (node.activation_expires_at and node.activation_expires_at < utcnow())
        ):
            raise Unauthorized("Mã kích hoạt không hợp lệ hoặc đã hết hạn")
        if c.settings.edge_mtls == "required" and not body.csr_pem:
            raise Unprocessable(
                "Core yêu cầu mTLS: Edge phải gửi CSR khi kích hoạt (cập nhật Edge Agent)"
            )
        issued = await _issue_edge_cert(c, s, node, body.csr_pem) if body.csr_pem else None
        key, prefix, digest = new_api_key("edge")
        node.api_key_hash, node.api_key_prefix = digest, prefix
        node.status, node.activated_at, node.version = "ACTIVE", utcnow(), body.version
        node.activation_code_hash = None  # mã dùng một lần
        await c.audit.append(
            s,
            org_id=node.org_id,
            actor_type="edge",
            actor_id=str(node.id),
            action="edge.activated",
            target_type="edge_node",
            target_id=node.id,
            data={"cert_serial": issued.serial if issued else None},
            ip=client_ip(request),
        )
        return ActivateOut(
            edge_id=node.id,
            org_id=node.org_id,
            name=node.name,
            api_key=key,
            client_cert_pem=issued.pem if issued else None,
            ca_cert_pem=c.edge_ca.ca_pem if issued else None,
            cert_not_after=issued.not_after if issued else None,
        )


@router.post("/cert", response_model=CertOut)
async def renew_cert(
    body: CertRenewIn,
    request: Request,
    e: Principal = Depends(current_edge),
    c: Container = Depends(get_container),
) -> CertOut:
    """Gia hạn/đổi chứng chỉ client: CSR mới (khóa mới) ⇒ chứng chỉ cũ hết hiệu lực ngay khi thay."""
    async with c.db.session(owner=True) as s:
        node = await s.get(EdgeNode, e.edge_node_id)
        if node is None:
            raise Unauthorized("Thiết bị không tồn tại")
        old = node.cert_serial
        issued = await _issue_edge_cert(c, s, node, body.csr_pem)
        await c.audit.append(
            s,
            org_id=node.org_id,
            actor_type="edge",
            actor_id=str(node.id),
            action="edge.cert_renewed",
            target_type="edge_node",
            target_id=node.id,
            data={"old_serial": old, "new_serial": issued.serial},
            ip=client_ip(request),
        )
        return CertOut(
            client_cert_pem=issued.pem,
            ca_cert_pem=c.edge_ca.ca_pem,
            cert_not_after=issued.not_after,
        )


@router.get("/config", response_model=list[EdgeSessionConfig])
async def config(
    e: Principal = Depends(current_edge), c: Container = Depends(get_container)
) -> list[EdgeSessionConfig]:
    """Các ca thi sắp/đang diễn ra tại phòng do Edge này phụ trách (cửa sổ ±2 giờ)."""
    now = utcnow()
    out: list[EdgeSessionConfig] = []
    async with c.db.session(e.org_id) as s:
        rooms = (await s.scalars(select(Room).where(Room.edge_node_id == e.edge_node_id))).all()
        for room in rooms:
            rows = (
                await s.execute(
                    select(ExamSession, RoomAllocation)
                    .join(RoomAllocation, RoomAllocation.session_id == ExamSession.id)
                    .where(
                        RoomAllocation.room_id == room.id,
                        RoomAllocation.status == "ACTIVE",
                        ExamSession.status.in_(ACTIVE_STATUSES),
                        ExamSession.starts_at <= now + timedelta(hours=2),
                        ExamSession.ends_at >= now - timedelta(hours=2),
                    )
                )
            ).all()
            devices = (
                await s.scalars(
                    select(Device).where(Device.room_id == room.id, Device.kind == "camera")
                )
            ).all()
            cams = []
            for d in devices:
                cal = await s.scalar(
                    select(CameraCalibration).where(
                        CameraCalibration.device_id == d.id, CameraCalibration.is_active
                    )
                )
                cams.append(
                    CameraConfig(
                        camera_id=str(d.id),
                        source=f"{c.settings.media_rtsp_base}/{d.stream_path}",
                        role=d.role,
                        homography=cal.homography if cal else None,
                        yaw_deg=cal.yaw_deg if cal else float(d.config.get("yaw_deg", 0.0)),
                        desk_line_y=d.config.get("desk_line_y"),
                        seat_ids=_uuids(d.config.get("seat_ids", [])),
                    )
                )
            for sess, alloc in rows:
                seats = (
                    await s.execute(
                        select(Seat, SeatAssignment)
                        .outerjoin(
                            SeatAssignment,
                            and_(
                                SeatAssignment.seat_id == Seat.id,
                                SeatAssignment.room_allocation_id == alloc.id,
                                SeatAssignment.status != "CANCELLED",
                            ),
                        )
                        .where(Seat.room_id == room.id, Seat.is_active)
                        .order_by(Seat.row, Seat.col)
                    )
                ).all()
                acc: dict[uuid.UUID, dict[str, float]] = {}
                cand_ids = [sa.candidate_id for _, sa in seats if sa is not None]
                for a in (
                    await s.scalars(
                        select(Accommodation).where(Accommodation.candidate_id.in_(cand_ids))
                    )
                ).all():
                    acc[a.candidate_id] = {k: float(v) for k, v in a.weight_overrides.items()}
                policy = (
                    PolicyProfile.model_validate(sess.policy_snapshot)
                    if sess.policy_snapshot
                    else PolicyProfile()
                )
                out.append(
                    EdgeSessionConfig(
                        session_id=sess.id,
                        room_id=room.id,
                        room_code=room.code,
                        starts_at=sess.starts_at,
                        ends_at=sess.ends_at,
                        policy=policy,
                        cameras=cams,
                        seats=[
                            SeatConfig(
                                seat_id=seat.id,
                                label=seat.label,
                                row=seat.row,
                                col=seat.col,
                                x_m=seat.x_m,
                                y_m=seat.y_m,
                                orientation_deg=seat.orientation_deg,
                                candidate_id=sa.candidate_id if sa else None,
                                seat_assignment_id=sa.id if sa else None,
                                accommodation=acc.get(sa.candidate_id, {}) if sa else {},
                            )
                            for seat, sa in seats
                        ],
                    )
                )
    return out


def _uuids(values: Any) -> list[uuid.UUID]:
    out = []
    for v in values if isinstance(values, list) else []:
        try:
            out.append(uuid.UUID(str(v)))
        except ValueError:
            continue
    return out


class SessionState(ApiModel):
    session_id: uuid.UUID
    status: str
    permitted_absences: list[uuid.UUID]
    reverify_seat_assignments: list[uuid.UUID]


@router.get("/sessions/{session_id}/state", response_model=SessionState)
async def session_state(
    session_id: uuid.UUID,
    e: Principal = Depends(current_edge),
    c: Container = Depends(get_container),
) -> SessionState:
    async with c.db.session(e.org_id) as s:
        sess = found(await s.get(ExamSession, session_id), "Ca thi")
        absences = (
            await s.scalars(
                select(PermittedAbsence)
                .join(SeatAssignment, SeatAssignment.id == PermittedAbsence.seat_assignment_id)
                .where(SeatAssignment.session_id == session_id)
            )
        ).all()
        recent = utcnow() - timedelta(minutes=10)
        return SessionState(
            session_id=session_id,
            status=sess.status,
            permitted_absences=[a.seat_assignment_id for a in absences if a.ended_at is None],
            reverify_seat_assignments=[
                a.seat_assignment_id
                for a in absences
                if a.ended_at and a.ended_at >= recent and not a.reverified
            ],
        )


class IngestOut(ApiModel):
    accepted: int
    duplicates: int
    rejected: int
    incidents_created: int
    incidents_updated: int
    suppressed: int
    reasons: dict[str, int]


@router.post("/events", response_model=IngestOut)
async def post_events(
    batch: EventBatch, e: Principal = Depends(current_edge), c: Container = Depends(get_container)
) -> IngestOut:
    if e.edge_node_id is None:
        raise Unauthorized("Thiếu danh tính Edge")
    async with c.db.session(e.org_id) as s:
        node = await s.get(EdgeNode, e.edge_node_id)
        if node is None or batch.edge_node != node.name:
            raise Unprocessable("edge_node trong lô không khớp danh tính thiết bị")
        res = await ingest_batch(s, e.org_id, e.edge_node_id, batch)
    for subject, payload in res.realtime:  # sau khi giao dịch đã commit
        await c.bus.publish_rt(subject, payload)
    return IngestOut(
        accepted=res.accepted,
        duplicates=res.duplicates,
        rejected=res.rejected,
        incidents_created=res.incidents_created,
        incidents_updated=res.incidents_updated,
        suppressed=res.suppressed,
        reasons=res.reasons,
    )


@router.post("/signals", status_code=204)
async def post_signals(
    rows: list[SignalMinute],
    e: Principal = Depends(current_edge),
    c: Container = Depends(get_container),
) -> None:
    if len(rows) > 5000:
        raise Unprocessable("Tối đa 5000 dòng mỗi lần")
    async with c.db.session(e.org_id) as s:
        for r in rows:
            metrics = r.model_dump(mode="json", exclude={"session_id", "candidate_id", "minute"})
            stmt = pg_insert(SignalMinuteRow).values(
                org_id=e.org_id,
                session_id=r.session_id,
                candidate_id=r.candidate_id,
                minute=r.minute,
                metrics=metrics,
            )
            await s.execute(
                stmt.on_conflict_do_update(
                    index_elements=["session_id", "candidate_id", "minute"],
                    set_={"metrics": metrics},
                )
            )


#: Lệch giờ Edge–Core quá ngưỡng này ⇒ cảnh báo (máy Edge chưa đồng bộ NTP)
CLOCK_SKEW_WARN_S = 2.0


@router.post("/heartbeat", status_code=204)
async def heartbeat(
    hb: EdgeHeartbeat, e: Principal = Depends(current_edge), c: Container = Depends(get_container)
) -> None:
    received = utcnow()
    # Giờ Edge lệch giờ Core (dương = Edge chậm hơn). Nhịp tim gửi ngay khi tạo ⇒ độ trễ mạng chỉ vài mili giây.
    skew = round((received - hb.at).total_seconds(), 1)
    if abs(skew) > CLOCK_SKEW_WARN_S:
        log.warning("edge_clock_skew", edge=hb.edge_node, skew_s=skew)
    async with c.db.session(e.org_id) as s:
        node = found(await s.get(EdgeNode, e.edge_node_id), "Edge")
        node.heartbeat = {**hb.model_dump(mode="json"), "clock_skew_s": skew}
        node.last_heartbeat_at = received
        node.version = hb.version
        for cam in hb.cameras:
            try:
                dev = await s.get(Device, uuid.UUID(cam.camera_id))
            except ValueError:
                dev = None
            if dev is not None:
                dev.status, dev.last_seen_at = cam.status, utcnow()
    await c.bus.publish_rt(
        rt_subject(e.org_id, "edge", e.edge_node_id),
        {"type": "edge.heartbeat", "edge": {**hb.model_dump(mode="json"), "clock_skew_s": skew}},
    )


class PresignIn(ApiModel):
    session_id: uuid.UUID
    kind: Literal["clip", "frame", "audio", "rf_log"]
    content_type: str = Field(
        pattern=r"^(video/mp4|video/webm|image/jpeg|image/webp|audio/ogg|audio/wav|application/json)$"
    )
    size: int = Field(gt=0, le=200 * 1024 * 1024)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    captured_from: AwareDatetime
    captured_to: AwareDatetime
    camera_id: str | None = Field(default=None, max_length=64)
    subject_box: list[float] | None = Field(
        default=None,
        min_length=4,
        max_length=4,
        description="Vùng chủ thể (x1, y1, x2, y2) chuẩn hóa 0–1 — khi xuất bản làm mờ, chỉ giữ khuôn mặt trong vùng này",
    )

    @field_validator("subject_box")
    @classmethod
    def _box(cls, v: list[float] | None) -> list[float] | None:
        if v is not None and not (0.0 <= v[0] < v[2] <= 1.0 and 0.0 <= v[1] < v[3] <= 1.0):
            raise ValueError("subject_box phải là x1 < x2, y1 < y2 trong [0, 1]")
        return v


class PresignOut(ApiModel):
    evidence_id: uuid.UUID
    storage_key: str
    upload_url: str
    headers: dict[str, str]


_EXT = {
    "video/mp4": "mp4",
    "video/webm": "webm",
    "image/jpeg": "jpg",
    "image/webp": "webp",
    "audio/ogg": "ogg",
    "audio/wav": "wav",
    "application/json": "json",
}


@router.post("/evidence/presign", response_model=PresignOut)
async def presign(
    body: PresignIn, e: Principal = Depends(current_edge), c: Container = Depends(get_container)
) -> PresignOut:
    async with c.db.session(e.org_id) as s:
        sess = found(await s.get(ExamSession, body.session_id), "Ca thi")
        if sess.status in (SessionStatus.SEALED.value, SessionStatus.ARCHIVED.value):
            raise Unprocessable("Ca thi đã niêm phong — không nhận thêm bằng chứng")
        eid = uuid7()
        key = (
            f"org/{e.org_id}/session/{body.session_id}/{body.kind}/{eid}.{_EXT[body.content_type]}"
        )
        s.add(
            Evidence(
                id=eid,
                org_id=e.org_id,
                session_id=body.session_id,
                kind=body.kind,
                storage_key=key,
                sha256=body.sha256,
                size=body.size,
                mime=body.content_type,
                captured_from=body.captured_from,
                captured_to=body.captured_to,
                camera_id=body.camera_id,
                status="PENDING",
                source="edge",
                meta={"subject_box": body.subject_box} if body.subject_box else {},
                created_by=str(e.edge_node_id),
            )
        )
    return PresignOut(
        evidence_id=eid,
        storage_key=key,
        upload_url=c.storage.presign_put(key, body.content_type),
        headers={"Content-Type": body.content_type},
    )


class CompleteOut(ApiModel):
    evidence_id: uuid.UUID
    status: str


@router.post("/evidence/{evidence_id}/complete", response_model=CompleteOut)
async def complete_upload(
    evidence_id: uuid.UUID,
    e: Principal = Depends(current_edge),
    c: Container = Depends(get_container),
) -> CompleteOut:
    """Core TỰ tính lại SHA-256 từ kho (không tin số liệu Edge gửi) rồi mới đánh dấu VERIFIED."""
    async with c.db.session(e.org_id) as s:
        ev = found(await s.get(Evidence, evidence_id), "Bằng chứng")
        if ev.status == "VERIFIED":
            return CompleteOut(evidence_id=ev.id, status=ev.status)
        try:
            digest, size = await c.storage.sha256_of(ev.storage_key)
        except Exception as exc:
            raise NotFound("Chưa thấy file trên kho lưu trữ") from exc
        ev.uploaded_at = utcnow()
        if digest == ev.sha256 and size == ev.size:
            ev.status, ev.verified_at = "VERIFIED", utcnow()
        else:
            ev.status = "FAILED"
            await c.audit.append(
                s,
                org_id=e.org_id,
                actor_type="edge",
                actor_id=e.actor_id,
                action="evidence.hash_mismatch",
                target_type="evidence",
                target_id=ev.id,
                data={"expected": ev.sha256, "actual": digest},
            )
        return CompleteOut(evidence_id=ev.id, status=ev.status)


class VerifyFaceIn(ApiModel):
    session_id: uuid.UUID
    seat_assignment_id: uuid.UUID
    embedding: list[float] = Field(min_length=EMBEDDING_DIM, max_length=EMBEDDING_DIM)
    quality: float = Field(ge=0, le=1)


class VerifyFaceOut(ApiModel):
    match: bool | None
    score: float | None
    threshold: float
    reason: str | None = None


@router.post("/verify-face", response_model=VerifyFaceOut)
async def verify_face(
    body: VerifyFaceIn, e: Principal = Depends(current_edge), c: Container = Depends(get_container)
) -> VerifyFaceOut:
    async with c.db.session(e.org_id) as s:
        sess = found(await s.get(ExamSession, body.session_id), "Ca thi")
        sa = found(await s.get(SeatAssignment, body.seat_assignment_id), "Phân chỗ")
        if sa.session_id != sess.id:
            raise Unprocessable("Phân chỗ không thuộc ca thi")
        policy = (
            PolicyProfile.model_validate(sess.policy_snapshot)
            if sess.policy_snapshot
            else PolicyProfile()
        )
        threshold = policy.face_match_threshold
        if body.quality < 0.35:
            return VerifyFaceOut(
                match=None,
                score=None,
                threshold=threshold,
                reason="Chất lượng ảnh thấp — bỏ qua lần so này",
            )
        tpl = await load_template(c, s, e.org_id, sa.candidate_id)
        if tpl is None:
            return VerifyFaceOut(
                match=None,
                score=None,
                threshold=threshold,
                reason="Thí sinh không có mẫu khuôn mặt",
            )
        score = round(cosine(np.asarray(body.embedding, dtype=np.float32), tpl), 4)
        match = score >= threshold
        absence = await s.scalar(
            select(PermittedAbsence).where(
                PermittedAbsence.seat_assignment_id == sa.id,
                PermittedAbsence.ended_at.is_not(None),
                PermittedAbsence.reverified.is_(False),
            )
        )
        if absence is not None and match:
            absence.reverified = True
        if not match:
            await c.audit.append(
                s,
                org_id=e.org_id,
                actor_type="edge",
                actor_id=e.actor_id,
                action="identity.mismatch",
                target_type="seat_assignment",
                target_id=sa.id,
                data={"score": score},
            )
        return VerifyFaceOut(match=match, score=score, threshold=threshold)


@router.get("/whoami")
async def whoami(e: Principal = Depends(current_edge)) -> dict[str, Any]:
    return {"edge_id": str(e.edge_node_id), "org_id": str(e.org_id), "name": e.username}
