"""Quyền của chủ thể dữ liệu (P6.5, docs/compliance/dsr-process.md): xuất dữ liệu, xóa/ẩn danh có giữ pháp lý.

- Rút đồng ý: `POST /api/v1/candidates/{id}/consents` với `granted=false` (sinh trắc ⇒ xóa ngay mẫu khuôn mặt).
- Xuất dữ liệu: MỌI dữ liệu về thí sinh dưới dạng JSON đọc được — trừ đặc trưng sinh trắc (chỉ siêu dữ liệu: vô ích với
  chủ thể, rủi ro cao nếu lộ) và danh tính NGƯỜI KHÁC (bạn cùng cặp nghi thông đồng, cán bộ thao tác) — đó là dữ liệu
  của người khác. Bằng chứng hình ảnh cung cấp riêng dưới dạng làm mờ người không liên quan.
- Xóa: tạm hoãn khi còn vụ việc/khiếu nại chưa kết thúc (giữ để bảo vệ chính quyền khiếu nại của thí sinh). Xóa hẳn dữ
  liệu nhạy cảm/chi tiết; hồ sơ thi đơn vị buộc phải lưu (kết quả, điểm danh, vụ việc đã kết luận) được giữ nhưng
  ẩn danh hóa (hồ sơ thí sinh không còn định danh). Mỗi lần xóa có chứng nhận xóa + nhật ký kiểm toán.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections import Counter
from datetime import UTC, datetime
from typing import Any

from argus_contracts import IncidentStatus
from argus_contracts.base import ApiModel
from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import Field
from sqlalchemy import delete, func, or_, select, update

from argus_api.container import Container
from argus_api.db.models import (
    Accommodation,
    Appeal,
    AuditRecord,
    Candidate,
    CheckIn,
    CollusionFinding,
    Consent,
    DeletionCertificate,
    DetectionEventRow,
    Evidence,
    FaceTemplate,
    Incident,
    IntegrityReport,
    ResponseSheet,
    SeatAssignment,
    SignalMinuteRow,
    Telemetry,
)
from argus_api.deps import get_container, require
from argus_api.errors import Conflict
from argus_api.modules.common import audit, candidate_name, found, utcnow
from argus_api.security.authz import Perm, Principal
from argus_api.security.crypto import DataClass, aad_for

router = APIRouter(prefix="/api/v1", tags=["Quyền chủ thể dữ liệu"])

#: Vụ việc đã có kết cục cuối — còn trạng thái khác ⇒ giữ pháp lý (thí sinh còn quyền khiếu nại/đang xử lý)
FINAL_INCIDENT = {
    IncidentStatus.DISMISSED.value,
    IncidentStatus.MERGED.value,
    IncidentStatus.UPHELD.value,
    IncidentStatus.OVERTURNED.value,
    IncidentStatus.CLOSED.value,
}
EXPORT_NOTICE = (
    "Bản sao dữ liệu cá nhân của thí sinh do hệ thống ARGUS lưu. Không gồm: đặc trưng sinh trắc (chỉ có siêu dữ liệu), "
    "danh tính người khác (bạn cùng cặp phân tích, cán bộ thao tác). Hình ảnh/video bằng chứng được cung cấp riêng dưới "
    "dạng làm mờ người không liên quan."
)


async def _affected(s: Any, stmt: Any) -> int:
    """Số dòng bị xóa/cập nhật (CursorResult.rowcount)."""
    return int(getattr(await s.execute(stmt), "rowcount", 0) or 0)


def _iso(v: datetime | None) -> str | None:
    return v.isoformat() if v else None


async def _pii(c: Container, s: Any, cand: Candidate, field: str, blob: bytes | None) -> str | None:
    if not blob:
        return None
    return await c.keyring.decrypt_str(
        s, cand.org_id, DataClass.PII, blob, aad_for("candidate", field, cand.id)
    )


@router.get("/candidates/{candidate_id}/data-export")
async def data_export(
    candidate_id: uuid.UUID,
    p: Principal = Depends(require(Perm.DSR_MANAGE)),
    c: Container = Depends(get_container),
) -> Response:
    async with c.db.session(p.org_id) as s:
        cand = found(await s.get(Candidate, candidate_id), "Thí sinh")
        cid = cand.id
        profile = {
            "code": cand.code,
            "full_name": await candidate_name(c, s, cand),
            "dob": await _pii(c, s, cand, "dob", cand.dob_enc),
            "national_id": await _pii(c, s, cand, "national_id", cand.national_id_enc),
            "email": await _pii(c, s, cand, "email", cand.email_enc),
            "class_group": cand.class_group,
            "is_active": cand.is_active,
        }
        consents = [
            {
                "purpose": x.purpose,
                "text_version": x.text_version,
                "text_sha256": x.text_hash,
                "granted_at": _iso(x.granted_at),
                "withdrawn_at": _iso(x.withdrawn_at),
                "method": x.method,
            }
            for x in (
                await s.scalars(
                    select(Consent).where(Consent.candidate_id == cid).order_by(Consent.granted_at)
                )
            ).all()
        ]
        templates = [
            {
                "created_at": _iso(t.created_at),
                "model_version": t.model_version,
                "quality": t.quality,
                "liveness_score": t.liveness_score,
                "is_active": t.is_active,
            }
            for t in (
                await s.scalars(select(FaceTemplate).where(FaceTemplate.candidate_id == cid))
            ).all()
        ]
        accommodations = [
            {"kind": a.kind, "notes": a.notes, "valid_until": _iso(a.valid_until)}
            for a in (
                await s.scalars(select(Accommodation).where(Accommodation.candidate_id == cid))
            ).all()
        ]
        seats = (
            await s.scalars(select(SeatAssignment).where(SeatAssignment.candidate_id == cid))
        ).all()
        checkins = (
            {
                ci.seat_assignment_id: ci
                for ci in (
                    await s.scalars(
                        select(CheckIn).where(CheckIn.seat_assignment_id.in_([x.id for x in seats]))
                    )
                ).all()
            }
            if seats
            else {}
        )
        sessions = [
            {
                "session_id": str(x.session_id),
                "seat_id": str(x.seat_id) if x.seat_id else None,
                "status": x.status,
                "checked_in_at": _iso(x.checked_in_at),
                "check_in": (
                    {
                        "method": ci.method,
                        "decision": ci.decision,
                        "match_score": ci.match_score,
                        "liveness_passed": ci.liveness_passed,
                    }
                    if (ci := checkins.get(x.id))
                    else None
                ),
            }
            for x in seats
        ]
        responses = [
            {
                "exam_id": str(r.exam_id),
                "session_id": str(r.session_id),
                "answers": r.answers_canonical,
                "score": r.score,
                "submitted_at": _iso(r.submitted_at),
            }
            for r in (
                await s.scalars(select(ResponseSheet).where(ResponseSheet.candidate_id == cid))
            ).all()
        ]
        incidents = (
            await s.scalars(
                select(Incident).where(Incident.candidate_id == cid).order_by(Incident.opened_at)
            )
        ).all()
        inc_ids = [i.id for i in incidents]
        appeals: dict[uuid.UUID, list[dict[str, Any]]] = {}
        evidence: list[dict[str, Any]] = []
        if inc_ids:
            for a in (await s.scalars(select(Appeal).where(Appeal.incident_id.in_(inc_ids)))).all():
                appeals.setdefault(a.incident_id, []).append(
                    {
                        "submitted_at": _iso(a.submitted_at),
                        "text": a.text,
                        "status": a.status,
                        "decided_at": _iso(a.decided_at),
                        "decision_notes": a.decision_notes,
                    }
                )
            evidence = [
                {
                    "evidence_id": str(e.id),
                    "incident_id": str(e.incident_id),
                    "kind": e.kind,
                    "captured_from": _iso(e.captured_from),
                    "captured_to": _iso(e.captured_to),
                    "sha256": e.sha256,
                }
                for e in (
                    await s.scalars(select(Evidence).where(Evidence.incident_id.in_(inc_ids)))
                ).all()
            ]
        events = [
            {
                "behavior": e.behavior,
                "state": e.state,
                "ts_start": _iso(e.ts_start),
                "ts_end": _iso(e.ts_end),
                "confidence": e.confidence,
            }
            for e in (
                await s.scalars(
                    select(DetectionEventRow)
                    .where(DetectionEventRow.candidate_id == cid)
                    .order_by(DetectionEventRow.ts_start)
                )
            ).all()
        ]
        minutes = (
            await s.scalars(
                select(SignalMinuteRow)
                .where(SignalMinuteRow.candidate_id == cid)
                .order_by(SignalMinuteRow.minute)
            )
        ).all()
        reports = [
            {
                "session_id": str(r.session_id),
                "tier": r.tier,
                "p_max": r.p_max,
                "summary": r.summary,
            }
            for r in (
                await s.scalars(select(IntegrityReport).where(IntegrityReport.candidate_id == cid))
            ).all()
        ]
        collusion = [
            {
                "matches": f.matches,
                "wrong_matches": f.wrong_matches,
                "expected": f.expected,
                "omega": f.omega,
                "p_value": f.p_value,
                "q_value": f.q_value,
                "flagged": f.flagged,
                "partner": "ẩn — dữ liệu của người khác",
            }
            for f in (
                await s.scalars(
                    select(CollusionFinding).where(
                        or_(
                            CollusionFinding.candidate_a == cid, CollusionFinding.candidate_b == cid
                        )
                    )
                )
            ).all()
        ]
        tele = (
            await s.execute(
                select(Telemetry.kind, func.count(), func.min(Telemetry.at), func.max(Telemetry.at))
                .where(Telemetry.candidate_id == cid)
                .group_by(Telemetry.kind)
            )
        ).all()
        access = [
            {"at": _iso(r.at), "action": r.action}
            for r in (
                await s.scalars(
                    select(AuditRecord)
                    .where(
                        AuditRecord.target_type == "candidate", AuditRecord.target_id == str(cid)
                    )
                    .order_by(AuditRecord.seq)
                )
            ).all()
        ]
        package = {
            "schema": "argus.dsr_export.v1",
            "generated_at": datetime.now(UTC).isoformat(),
            "candidate_id": str(cid),
            "notice": EXPORT_NOTICE,
            "profile": profile,
            "consents": consents,
            "biometric_templates": templates,
            "accommodations": accommodations,
            "exam_sessions": sessions,
            "responses": responses,
            "incidents": [
                {
                    "id": str(i.id),
                    "session_id": str(i.session_id),
                    "family": i.family,
                    "behaviors": list(i.behaviors),
                    "severity": i.severity,
                    "status": i.status,
                    "opened_at": _iso(i.opened_at),
                    "decided_at": _iso(i.decided_at),
                    "sanction": i.sanction,
                    "explanation": i.explanation,
                    "appeals": appeals.get(i.id, []),
                }
                for i in incidents
            ],
            "evidence": evidence,
            "detection_events": events,
            "signal_minutes": [
                {"session_id": str(m.session_id), "minute": _iso(m.minute), "metrics": m.metrics}
                for m in minutes
            ],
            "integrity_reports": reports,
            "collusion_findings": collusion,
            "telemetry_summary": [
                {"kind": k, "count": n, "from": _iso(a), "to": _iso(b)} for k, n, a, b in tele
            ],
            "access_log": access,
        }
        await audit(
            c,
            s,
            p,
            "dsr.data_exported",
            "candidate",
            cid,
            {"sections": {k: len(v) for k, v in package.items() if isinstance(v, list)}},
        )
    body = json.dumps(package, ensure_ascii=False, indent=1, default=str)
    return Response(
        body,
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="du-lieu-thi-sinh-{cand.code}.json"',
            "Cache-Control": "no-store",
        },
    )


class SubjectOut(ApiModel):
    id: uuid.UUID
    code: str
    is_active: bool
    active_consents: list[str]
    has_biometric_template: bool
    open_incidents: int


@router.get("/privacy/subjects", response_model=list[SubjectOut])
async def find_subject(
    code: str = Query(
        min_length=2, max_length=32, description="Mã thí sinh do người yêu cầu cung cấp"
    ),
    p: Principal = Depends(require(Perm.DSR_MANAGE)),
    c: Container = Depends(get_container),
) -> list[SubjectOut]:
    """Tra cứu chủ thể theo mã để xử lý yêu cầu — KHÔNG trả dữ liệu định danh (người xử lý không cần xem hồ sơ)."""
    async with c.db.session(p.org_id) as s:
        out = []
        for cand in (
            await s.scalars(select(Candidate).where(Candidate.code == code.strip()))
        ).all():
            consents = (
                await s.scalars(
                    select(Consent.purpose).where(
                        Consent.candidate_id == cand.id, Consent.withdrawn_at.is_(None)
                    )
                )
            ).all()
            has_tpl = bool(
                await s.scalar(
                    select(func.count())
                    .select_from(FaceTemplate)
                    .where(FaceTemplate.candidate_id == cand.id)
                )
            )
            open_inc = int(
                await s.scalar(
                    select(func.count())
                    .select_from(Incident)
                    .where(Incident.candidate_id == cand.id, Incident.status.not_in(FINAL_INCIDENT))
                )
                or 0
            )
            out.append(
                SubjectOut(
                    id=cand.id,
                    code=cand.code,
                    is_active=cand.is_active,
                    active_consents=sorted(set(consents)),
                    has_biometric_template=has_tpl,
                    open_incidents=open_inc,
                )
            )
        await audit(
            c,
            s,
            p,
            "dsr.subject_lookup",
            "candidate",
            out[0].id if out else None,
            {"found": len(out)},
        )
        return out


class EraseIn(ApiModel):
    request_ref: str = Field(
        min_length=2, max_length=64, description="Số hồ sơ yêu cầu của chủ thể dữ liệu"
    )
    reason: str = Field(min_length=5, max_length=500)


class EraseOut(ApiModel):
    certificate_id: uuid.UUID
    erased: dict[str, int]
    retained: list[str]


RETAINED = [
    "Kết quả bài thi và điểm danh — hồ sơ thi đơn vị buộc phải lưu theo quy chế; đã ẩn danh (hồ sơ thí sinh không còn định danh)",
    "Vụ việc đã kết luận, sự kiện và bằng chứng liên quan — lưu theo chính sách lưu giữ rồi tự xóa; liên kết tới hồ sơ đã ẩn danh",
    "Bản ghi đồng ý (đã đánh dấu rút) — chứng cứ về tính hợp pháp của việc xử lý trước đây",
    "Nhật ký kiểm toán — chuỗi băm chống sửa, không xóa từng bản ghi",
]


@router.post("/candidates/{candidate_id}/erase", response_model=EraseOut)
async def erase(
    candidate_id: uuid.UUID,
    body: EraseIn,
    p: Principal = Depends(require(Perm.DSR_MANAGE)),
    c: Container = Depends(get_container),
) -> EraseOut:
    async with c.db.session(p.org_id) as s:
        cand = found(await s.get(Candidate, candidate_id), "Thí sinh")
        cid = cand.id
        hold = await s.scalar(
            select(func.count())
            .select_from(Incident)
            .where(Incident.candidate_id == cid, Incident.status.not_in(FINAL_INCIDENT))
        )
        if hold:
            raise Conflict(
                f"Đang có {hold} vụ việc/khiếu nại chưa kết thúc — tạm hoãn xóa để bảo vệ quyền khiếu nại của thí sinh; "
                "xóa được sau khi vụ việc có kết cục cuối (thông báo lý do và thời hạn cho người yêu cầu)"
            )
        erased: Counter[str] = Counter()
        for name, stmt in (
            ("biometric_templates", delete(FaceTemplate).where(FaceTemplate.candidate_id == cid)),
            ("accommodations", delete(Accommodation).where(Accommodation.candidate_id == cid)),
            ("telemetry", delete(Telemetry).where(Telemetry.candidate_id == cid)),
            ("signal_minutes", delete(SignalMinuteRow).where(SignalMinuteRow.candidate_id == cid)),
            (
                "integrity_reports",
                delete(IntegrityReport).where(IntegrityReport.candidate_id == cid),
            ),
        ):
            erased[name] = await _affected(s, stmt)
        now = utcnow()
        erased["consents_withdrawn"] = await _affected(
            s,
            update(Consent)
            .where(Consent.candidate_id == cid, Consent.withdrawn_at.is_(None))
            .values(withdrawn_at=now),
        )
        # Ẩn danh hồ sơ: bỏ mọi trường định danh; mã thí sinh thay bằng mã giả (giữ ràng buộc duy nhất theo tổ chức)
        cand.code = f"DEL-{cid.hex[:12]}"
        cand.full_name_enc = b""
        cand.dob_enc = cand.national_id_enc = cand.national_id_bidx = cand.email_enc = None
        cand.class_group = None
        cand.is_active = False
        erased["profile_fields"] = 5
        scope = {
            "dsr_request": body.request_ref,
            "candidate_id": str(cid),
            "erased": dict(erased),
            "retained": RETAINED,
        }
        cert = DeletionCertificate(
            org_id=p.org_id,
            scope=scope,
            items=sum(erased.values()),
            manifest_sha256=hashlib.sha256(
                json.dumps(scope, ensure_ascii=False, sort_keys=True).encode()
            ).hexdigest(),
            approved_by=str(p.actor_id),
            executed_at=now,
        )
        s.add(cert)
        await s.flush()
        await audit(
            c,
            s,
            p,
            "dsr.erased",
            "candidate",
            cid,
            {
                "request_ref": body.request_ref,
                "reason": body.reason,
                "erased": dict(erased),
                "certificate_id": str(cert.id),
            },
        )
        return EraseOut(certificate_id=cert.id, erased=dict(erased), retained=RETAINED)
