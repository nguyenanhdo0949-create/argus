"""Thí sinh: hồ sơ mã hóa, nhập Excel/CSV, đồng ý xử lý dữ liệu, đăng ký khuôn mặt (F2, F3).

Quyền riêng tư (Phần VII.6):
- Họ tên, ngày sinh, CCCD, email mã hóa trường (lớp "pii"); CCCD có blind index để tra cứu.
- Sinh trắc học CHỈ được thu khi có đồng ý riêng còn hiệu lực (BIOMETRIC_VERIFICATION).
- Rút đồng ý sinh trắc ⇒ xóa ngay mẫu khuôn mặt.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
import uuid
from datetime import date
from typing import Any, Literal, cast

import numpy as np
from argus_contracts.base import ApiModel
from argus_contracts.ids import uuid7
from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import Response
from pydantic import EmailStr, Field
from sqlalchemy import CursorResult, delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from argus_api.container import Container
from argus_api.db.models import Candidate, Consent, FaceTemplate
from argus_api.db.models.candidates import CONSENT_PURPOSES
from argus_api.deps import get_container, require
from argus_api.errors import Conflict, Forbidden, Unprocessable
from argus_api.modules.common import Out, audit, candidate_name, found, utcnow
from argus_api.security.authz import Perm, Principal
from argus_api.security.crypto import DataClass, aad_for
from argus_api.services.face import (
    MODEL_VERSION,
    FaceError,
    decode_image,
    head_turn_problems,
    thumbnail_jpeg,
)

router = APIRouter(prefix="/api/v1/candidates", tags=["Thí sinh"])
CODE_RE = re.compile(r"^[A-Za-z0-9_-]{2,32}$")
CCCD_RE = re.compile(r"^\d{9}$|^\d{12}$")
MIN_ENROLL_QUALITY = 0.5
#: Ngưỡng cosine SFace mặc định (trùng kiosk) — khung quay đầu so với chính khung nhìn thẳng vừa chụp
LIVENESS_IDENTITY_THRESHOLD = 0.363

CONSENT_TEXTS = {
    "BIOMETRIC_VERIFICATION": (
        "v1",
        "Tôi đồng ý để đơn vị tổ chức thi xử lý dữ liệu khuôn mặt của tôi (dữ liệu sinh trắc học) chỉ nhằm "
        "xác thực danh tính tại kỳ thi. Mẫu khuôn mặt được mã hóa, không chia sẻ cho bên thứ ba và bị xóa khi "
        "hết thời hạn lưu trữ hoặc khi tôi rút lại sự đồng ý. Tôi có quyền từ chối và chọn xác thực thủ công.",
    ),
    "VIDEO_MONITORING": (
        "v1",
        "Tôi được thông báo phòng thi có ghi hình và phân tích hành vi bằng AI để bảo đảm liêm chính; mọi kết luận "
        "vi phạm do con người đưa ra và tôi có quyền khiếu nại.",
    ),
    "AUDIO_MONITORING": (
        "v1",
        "Tôi được thông báo phòng thi có phân tích âm thanh tại chỗ; âm thanh gốc không được lưu trừ khi có vụ việc.",
    ),
}


class CandidateIn(ApiModel):
    code: str = Field(min_length=2, max_length=32)
    full_name: str = Field(min_length=2, max_length=200)
    dob: date | None = None
    national_id: str | None = Field(default=None, max_length=20)
    email: EmailStr | None = None
    class_group: str | None = Field(default=None, max_length=64)


class CandidatePatch(ApiModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=200)
    class_group: str | None = Field(default=None, max_length=64)
    is_active: bool | None = None


class CandidateOut(Out):
    id: uuid.UUID
    code: str
    full_name: str
    class_group: str | None
    is_active: bool
    has_template: bool = False
    consents: list[str] = Field(default_factory=list)


class CandidateDetail(CandidateOut):
    dob: date | None = None
    national_id_masked: str | None = None
    email: str | None = None
    template_quality: float | None = None
    template_created_at: Any = None


class ImportRowError(ApiModel):
    row: int
    field: str
    message: str


class ImportReport(ApiModel):
    dry_run: bool
    total_rows: int
    created: int
    updated: int
    skipped: int
    errors: list[ImportRowError]


class ConsentIn(ApiModel):
    purpose: Literal["BIOMETRIC_VERIFICATION", "VIDEO_MONITORING", "AUDIO_MONITORING"]
    granted: bool
    text_version: str = "v1"


class EnrollmentOut(ApiModel):
    candidate_id: uuid.UUID
    quality: float
    face_px: int
    model_version: str
    yaw_deg: float
    #: True khi chụp kèm hai khung quay trái/phải và đạt liveness chủ động; None khi đăng ký từ ảnh có sẵn
    liveness_passed: bool | None = None


def _validate(body: CandidateIn) -> None:
    if not CODE_RE.match(body.code):
        raise Unprocessable("Mã thí sinh chỉ gồm chữ, số, '_' hoặc '-' (2–32 ký tự)")
    if body.national_id and not CCCD_RE.match(body.national_id.replace(" ", "")):
        raise Unprocessable("Số CCCD/CMND phải gồm 9 hoặc 12 chữ số")


async def _encrypt_fields(
    c: Container, s: AsyncSession, org_id: uuid.UUID, cand: Candidate, body: CandidateIn
) -> None:
    k = c.keyring
    cand.full_name_enc = await k.encrypt_str(
        s, org_id, DataClass.PII, body.full_name.strip(), aad_for("candidate", "full_name", cand.id)
    )
    cand.dob_enc = (
        await k.encrypt_str(
            s, org_id, DataClass.PII, body.dob.isoformat(), aad_for("candidate", "dob", cand.id)
        )
        if body.dob
        else None
    )
    if body.national_id:
        nid = body.national_id.replace(" ", "")
        cand.national_id_enc = await k.encrypt_str(
            s, org_id, DataClass.PII, nid, aad_for("candidate", "national_id", cand.id)
        )
        cand.national_id_bidx = k.blind_index(org_id, nid)
    cand.email_enc = (
        await k.encrypt_str(
            s, org_id, DataClass.PII, str(body.email), aad_for("candidate", "email", cand.id)
        )
        if body.email
        else None
    )


async def _active_consents(
    s: AsyncSession, candidate_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[str]]:
    rows = (
        await s.execute(
            select(Consent.candidate_id, Consent.purpose).where(
                Consent.candidate_id.in_(candidate_ids), Consent.withdrawn_at.is_(None)
            )
        )
    ).all()
    out: dict[uuid.UUID, list[str]] = {}
    for cid, purpose in rows:
        out.setdefault(cid, []).append(purpose)
    return out


async def _to_out(c: Container, s: AsyncSession, cands: list[Candidate]) -> list[CandidateOut]:
    ids = [x.id for x in cands]
    with_tpl = set(
        (
            await s.scalars(
                select(FaceTemplate.candidate_id).where(
                    FaceTemplate.candidate_id.in_(ids), FaceTemplate.is_active
                )
            )
        ).all()
    )
    consents = await _active_consents(s, ids)
    return [
        CandidateOut(
            id=x.id,
            code=x.code,
            full_name=await candidate_name(c, s, x),
            class_group=x.class_group,
            is_active=x.is_active,
            has_template=x.id in with_tpl,
            consents=consents.get(x.id, []),
        )
        for x in cands
    ]


@router.get("", response_model=list[CandidateOut])
async def list_candidates(
    q: str | None = Query(default=None, max_length=100),
    class_group: str | None = None,
    national_id: str | None = Query(default=None, max_length=20),
    limit: int = Query(200, ge=1, le=5000),
    offset: int = Query(0, ge=0),
    p: Principal = Depends(require(Perm.CANDIDATE_READ)),
    c: Container = Depends(get_container),
) -> Any:
    async with c.db.session(p.org_id) as s:
        stmt = select(Candidate).order_by(Candidate.code)
        if class_group:
            stmt = stmt.where(Candidate.class_group == class_group)
        if national_id:  # tra cứu bằng blind index — không giải mã toàn bộ bảng
            stmt = stmt.where(
                Candidate.national_id_bidx == c.keyring.blind_index(p.org_id, national_id)
            )
        rows = list((await s.scalars(stmt)).all())
        out = await _to_out(c, s, rows)
        if q:
            needle = q.strip().lower()
            out = [o for o in out if needle in o.code.lower() or needle in o.full_name.lower()]
        return out[offset : offset + limit]


@router.post("", response_model=CandidateOut, status_code=201)
async def create_candidate(
    body: CandidateIn,
    p: Principal = Depends(require(Perm.CANDIDATE_MANAGE)),
    c: Container = Depends(get_container),
) -> Any:
    _validate(body)
    async with c.db.session(p.org_id) as s:
        if await s.scalar(select(Candidate.id).where(Candidate.code == body.code.upper())):
            raise Conflict("Mã thí sinh đã tồn tại")
        cand = Candidate(
            id=uuid7(),
            org_id=p.org_id,
            code=body.code.upper(),
            class_group=body.class_group,
            full_name_enc=b"",
        )
        await _encrypt_fields(c, s, p.org_id, cand, body)
        s.add(cand)
        await s.flush()
        await audit(c, s, p, "candidate.created", "candidate", cand.id, {"code": cand.code})
        return (await _to_out(c, s, [cand]))[0]


@router.get("/{candidate_id}", response_model=CandidateDetail)
async def get_candidate(
    candidate_id: uuid.UUID,
    p: Principal = Depends(require(Perm.CANDIDATE_READ)),
    c: Container = Depends(get_container),
) -> Any:
    async with c.db.session(p.org_id) as s:
        cand = found(await s.get(Candidate, candidate_id), "Thí sinh")
        base = (await _to_out(c, s, [cand]))[0]
        detail = CandidateDetail(**base.model_dump())
        k = c.keyring
        if cand.dob_enc:
            detail.dob = date.fromisoformat(
                await k.decrypt_str(
                    s, p.org_id, DataClass.PII, cand.dob_enc, aad_for("candidate", "dob", cand.id)
                )
            )
        if cand.national_id_enc:
            nid = await k.decrypt_str(
                s,
                p.org_id,
                DataClass.PII,
                cand.national_id_enc,
                aad_for("candidate", "national_id", cand.id),
            )
            detail.national_id_masked = "*" * (len(nid) - 4) + nid[-4:]
        if cand.email_enc:
            detail.email = await k.decrypt_str(
                s, p.org_id, DataClass.PII, cand.email_enc, aad_for("candidate", "email", cand.id)
            )
        tpl = await s.scalar(
            select(FaceTemplate).where(FaceTemplate.candidate_id == cand.id, FaceTemplate.is_active)
        )
        if tpl:
            detail.template_quality = tpl.quality
            detail.template_created_at = tpl.created_at
        await audit(c, s, p, "candidate.viewed", "candidate", cand.id)
        return detail


@router.patch("/{candidate_id}", response_model=CandidateOut)
async def patch_candidate(
    candidate_id: uuid.UUID,
    body: CandidatePatch,
    p: Principal = Depends(require(Perm.CANDIDATE_MANAGE)),
    c: Container = Depends(get_container),
) -> Any:
    async with c.db.session(p.org_id) as s:
        cand = found(await s.get(Candidate, candidate_id), "Thí sinh")
        if body.full_name:
            cand.full_name_enc = await c.keyring.encrypt_str(
                s,
                p.org_id,
                DataClass.PII,
                body.full_name,
                aad_for("candidate", "full_name", cand.id),
            )
        if body.class_group is not None:
            cand.class_group = body.class_group or None
        if body.is_active is not None:
            cand.is_active = body.is_active
        await audit(
            c,
            s,
            p,
            "candidate.updated",
            "candidate",
            cand.id,
            {"fields": list(body.model_dump(exclude_none=True))},
        )
        return (await _to_out(c, s, [cand]))[0]


# ── Nhập hàng loạt ──
_HEADERS = {
    "code": {"code", "ma", "ma_thi_sinh", "mã thí sinh", "sbd", "so_bao_danh", "mssv"},
    "full_name": {"full_name", "ho_ten", "họ tên", "ho va ten", "họ và tên", "name"},
    "dob": {"dob", "ngay_sinh", "ngày sinh"},
    "national_id": {"national_id", "cccd", "cmnd", "so_cccd"},
    "email": {"email", "mail"},
    "class_group": {"class_group", "lop", "lớp", "nhom", "nhóm"},
}


def _read_rows(filename: str, data: bytes) -> list[dict[str, str]]:
    if filename.lower().endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        ws = wb.active
        if ws is None:
            return []
        values = [
            [("" if v is None else str(v)).strip() for v in row]
            for row in ws.iter_rows(values_only=True)
        ]
    else:
        text = data.decode("utf-8-sig", errors="replace")
        dialect = csv.Sniffer().sniff(text[:2048], delimiters=",;\t") if text.strip() else csv.excel
        values = [[v.strip() for v in row] for row in csv.reader(io.StringIO(text), dialect)]
    if not values:
        return []
    header = [h.strip().lower() for h in values[0]]
    mapping: dict[int, str] = {}
    for idx, h in enumerate(header):
        for field, aliases in _HEADERS.items():
            if h in aliases:
                mapping[idx] = field
    return [
        {mapping[i]: v for i, v in enumerate(row) if i in mapping} for row in values[1:] if any(row)
    ]


def _parse_date(raw: str) -> date:
    raw = raw.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d %H:%M:%S"):
        try:
            from datetime import datetime as _dt

            return _dt.strptime(raw, fmt).date()
        except ValueError:
            continue
    raise ValueError("Ngày sinh không đúng định dạng (dd/mm/yyyy hoặc yyyy-mm-dd)")


@router.post("/import", response_model=ImportReport)
async def import_candidates(
    file: UploadFile = File(...),
    dry_run: bool = Query(True, description="true = chỉ kiểm tra, không ghi"),
    p: Principal = Depends(require(Perm.CANDIDATE_MANAGE)),
    c: Container = Depends(get_container),
) -> ImportReport:
    data = await file.read()
    if len(data) > 10 * 1024 * 1024:
        raise Unprocessable("File quá lớn (tối đa 10 MB)")
    try:
        rows = _read_rows(file.filename or "data.csv", data)
    except Exception as exc:
        raise Unprocessable(
            "Không đọc được file — chỉ hỗ trợ CSV (UTF-8) hoặc Excel .xlsx"
        ) from exc
    report = ImportReport(
        dry_run=dry_run, total_rows=len(rows), created=0, updated=0, skipped=0, errors=[]
    )
    seen: set[str] = set()
    async with c.db.session(p.org_id) as s:
        existing = {x.code: x for x in (await s.scalars(select(Candidate))).all()}
        for i, row in enumerate(rows, start=2):
            try:
                body = CandidateIn(
                    code=row.get("code", "").upper(),
                    full_name=row.get("full_name", ""),
                    dob=_parse_date(row["dob"]) if row.get("dob") else None,
                    national_id=row.get("national_id") or None,
                    email=row.get("email") or None,
                    class_group=row.get("class_group") or None,
                )
                _validate(body)
            except Exception as exc:
                msg = str(exc).splitlines()[0][:200]
                report.errors.append(ImportRowError(row=i, field="*", message=msg))
                continue
            if body.code in seen:
                report.errors.append(
                    ImportRowError(row=i, field="code", message="Mã thí sinh bị lặp trong file")
                )
                continue
            seen.add(body.code)
            cand = existing.get(body.code)
            if dry_run:
                report.updated += cand is not None
                report.created += cand is None
                continue
            if cand is None:
                cand = Candidate(
                    id=uuid7(),
                    org_id=p.org_id,
                    code=body.code,
                    class_group=body.class_group,
                    full_name_enc=b"",
                )
                await _encrypt_fields(c, s, p.org_id, cand, body)
                s.add(cand)
                report.created += 1
            else:
                cand.class_group = body.class_group
                await _encrypt_fields(c, s, p.org_id, cand, body)
                report.updated += 1
        if not dry_run:
            await audit(
                c,
                s,
                p,
                "candidate.imported",
                "candidate",
                None,
                {
                    "created": report.created,
                    "updated": report.updated,
                    "errors": len(report.errors),
                },
            )
    return report


# ── Đồng ý xử lý dữ liệu ──
@router.get("/consent-texts/current")
async def consent_texts() -> dict[str, dict[str, str]]:
    return {
        k: {"version": v, "text": t, "sha256": hashlib.sha256(t.encode()).hexdigest()}
        for k, (v, t) in CONSENT_TEXTS.items()
    }


@router.post("/{candidate_id}/consents", status_code=204)
async def set_consent(
    candidate_id: uuid.UUID,
    body: ConsentIn,
    p: Principal = Depends(require(Perm.BIOMETRIC_ENROLL)),
    c: Container = Depends(get_container),
) -> None:
    if body.purpose not in CONSENT_PURPOSES:
        raise Unprocessable("Mục đích không hợp lệ")
    version, text = CONSENT_TEXTS[body.purpose]
    async with c.db.session(p.org_id) as s:
        found(await s.get(Candidate, candidate_id), "Thí sinh")
        now = utcnow()
        await s.execute(
            update(Consent)
            .where(
                Consent.candidate_id == candidate_id,
                Consent.purpose == body.purpose,
                Consent.withdrawn_at.is_(None),
            )
            .values(withdrawn_at=now)
        )
        if body.granted:
            s.add(
                Consent(
                    org_id=p.org_id,
                    candidate_id=candidate_id,
                    purpose=body.purpose,
                    text_version=version,
                    text_hash=hashlib.sha256(text.encode()).hexdigest(),
                    granted_at=now,
                    method="operator",
                    ip=p.ip,
                )
            )
        elif body.purpose == "BIOMETRIC_VERIFICATION":
            # Rút đồng ý sinh trắc ⇒ xóa ngay mẫu khuôn mặt (quyền của chủ thể dữ liệu)
            await s.execute(delete(FaceTemplate).where(FaceTemplate.candidate_id == candidate_id))
        await audit(
            c,
            s,
            p,
            "consent.granted" if body.granted else "consent.withdrawn",
            "candidate",
            candidate_id,
            {"purpose": body.purpose},
        )


# ── Sinh trắc học ──
@router.post("/{candidate_id}/enrollment", response_model=EnrollmentOut, status_code=201)
async def enroll_face(
    candidate_id: uuid.UUID,
    image: UploadFile = File(..., description="Ảnh khuôn mặt chính diện (JPEG/PNG)"),
    frame_left: UploadFile | None = File(
        None, description="Liveness chủ động (chụp webcam): khung thí sinh quay mặt sang TRÁI"
    ),
    frame_right: UploadFile | None = File(
        None, description="Liveness chủ động (chụp webcam): khung thí sinh quay mặt sang PHẢI"
    ),
    p: Principal = Depends(require(Perm.BIOMETRIC_ENROLL)),
    c: Container = Depends(get_container),
) -> EnrollmentOut:
    data = await image.read()
    if (frame_left is None) != (frame_right is None):
        raise Unprocessable("Liveness cần đủ hai khung: quay mặt sang trái và sang phải")
    turns = (
        (await frame_left.read(), await frame_right.read())
        if frame_left is not None and frame_right is not None
        else None
    )
    async with c.db.session(p.org_id) as s:
        cand = found(await s.get(Candidate, candidate_id), "Thí sinh")
        consent = await s.scalar(
            select(func.count())
            .select_from(Consent)
            .where(
                Consent.candidate_id == cand.id,
                Consent.purpose == "BIOMETRIC_VERIFICATION",
                Consent.withdrawn_at.is_(None),
            )
        )
        if not consent:
            raise Forbidden(
                "Thí sinh chưa đồng ý xử lý dữ liệu sinh trắc học — dùng xác thực thủ công"
            )
        try:
            img = decode_image(data)
            fa = c.face.analyze(img)
        except FaceError as exc:
            raise Unprocessable(str(exc)) from exc
        if fa.face_count != 1:
            raise Unprocessable("Ảnh đăng ký phải có đúng một khuôn mặt")
        if fa.quality < MIN_ENROLL_QUALITY:
            raise Unprocessable(
                f"Chất lượng ảnh chưa đạt ({fa.quality:.2f} < {MIN_ENROLL_QUALITY}): nhìn thẳng, đủ sáng, lại gần camera hơn"
            )
        liveness: bool | None = None
        if turns is not None:
            # Chụp trực tiếp tại bàn đăng ký: thí sinh làm theo hiệu lệnh quay đầu — ảnh in/màn hình bị loại
            try:
                left, right = (c.face.analyze(decode_image(t)) for t in turns)
            except FaceError as exc:
                raise Unprocessable(f"Khung liveness: {exc}") from exc
            problems = [
                f"Khung '{label}': cần đúng một khuôn mặt"
                for label, a in (("left", left), ("right", right))
                if a.face_count != 1
            ] + head_turn_problems(
                fa, left, right, [data, *turns], fa.embedding, LIVENESS_IDENTITY_THRESHOLD
            )
            if problems:
                raise Unprocessable("Chưa đạt liveness: " + "; ".join(problems))
            liveness = True
        await s.execute(
            update(FaceTemplate)
            .where(FaceTemplate.candidate_id == cand.id, FaceTemplate.is_active)
            .values(is_active=False)
        )
        tpl_id = uuid7()
        emb = await c.keyring.encrypt(
            s,
            p.org_id,
            DataClass.BIOMETRIC,
            fa.embedding.astype(np.float32).tobytes(),
            aad_for("face_template", "embedding", tpl_id),
        )
        thumb_raw = thumbnail_jpeg(img, fa.bbox)
        thumb = (
            await c.keyring.encrypt(
                s,
                p.org_id,
                DataClass.BIOMETRIC,
                thumb_raw,
                aad_for("face_template", "thumbnail", tpl_id),
            )
            if thumb_raw
            else None
        )
        s.add(
            FaceTemplate(
                id=tpl_id,
                org_id=p.org_id,
                candidate_id=cand.id,
                embedding_enc=emb,
                thumbnail_enc=thumb,
                model_version=MODEL_VERSION,
                quality=fa.quality,
                liveness_score=1.0 if liveness else None,
                created_by=p.user_id,
            )
        )
        await audit(
            c,
            s,
            p,
            "biometric.enrolled",
            "candidate",
            cand.id,
            {
                "quality": fa.quality,
                "model": MODEL_VERSION,
                "liveness": "active_head_turn" if liveness else None,
            },
        )
        return EnrollmentOut(
            candidate_id=cand.id,
            quality=fa.quality,
            face_px=fa.face_px,
            model_version=MODEL_VERSION,
            yaw_deg=round(fa.yaw_deg, 1),
            liveness_passed=liveness,
        )


@router.delete("/{candidate_id}/biometrics", status_code=204)
async def delete_biometrics(
    candidate_id: uuid.UUID,
    p: Principal = Depends(require(Perm.BIOMETRIC_ENROLL)),
    c: Container = Depends(get_container),
) -> None:
    async with c.db.session(p.org_id) as s:
        result = cast(
            CursorResult[Any],
            await s.execute(delete(FaceTemplate).where(FaceTemplate.candidate_id == candidate_id)),
        )
        await audit(
            c,
            s,
            p,
            "biometric.deleted",
            "candidate",
            candidate_id,
            {"templates": int(result.rowcount or 0)},
        )


@router.get("/{candidate_id}/thumbnail")
async def face_thumbnail(
    candidate_id: uuid.UUID,
    p: Principal = Depends(require(Perm.BIOMETRIC_ENROLL)),
    c: Container = Depends(get_container),
) -> Response:
    """Ảnh thu nhỏ để đối chiếu thủ công — mỗi lần xem đều ghi audit (dữ liệu C4)."""
    async with c.db.session(p.org_id) as s:
        tpl = found(
            await s.scalar(
                select(FaceTemplate).where(
                    FaceTemplate.candidate_id == candidate_id, FaceTemplate.is_active
                )
            ),
            "Mẫu khuôn mặt",
        )
        if not tpl.thumbnail_enc:
            raise Unprocessable("Không lưu ảnh thu nhỏ theo chính sách")
        raw = await c.keyring.decrypt(
            s,
            p.org_id,
            DataClass.BIOMETRIC,
            tpl.thumbnail_enc,
            aad_for("face_template", "thumbnail", tpl.id),
        )
        await audit(c, s, p, "biometric.thumbnail_viewed", "candidate", candidate_id)
    return Response(raw, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


async def load_template(
    c: Container, s: AsyncSession, org_id: uuid.UUID, candidate_id: uuid.UUID
) -> np.ndarray | None:
    tpl = await s.scalar(
        select(FaceTemplate).where(
            FaceTemplate.candidate_id == candidate_id, FaceTemplate.is_active
        )
    )
    if tpl is None:
        return None
    raw = await c.keyring.decrypt(
        s,
        org_id,
        DataClass.BIOMETRIC,
        tpl.embedding_enc,
        aad_for("face_template", "embedding", tpl.id),
    )
    return np.frombuffer(raw, dtype=np.float32).copy()
