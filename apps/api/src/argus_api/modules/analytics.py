"""Hậu kiểm: nhập đáp án, phân tích thông đồng (ω + BH-FDR + đồ thị), báo cáo liêm chính (F5, VI.9)."""

from __future__ import annotations

import asyncio
import csv
import io
import math
import uuid
from typing import Any

import numpy as np
from argus_analytics import analyze_collusion, canonicalize, collusion_graph
from argus_contracts.base import ApiModel
from fastapi import APIRouter, Depends, File, UploadFile
from pydantic import Field
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from argus_api.container import Container
from argus_api.db.models import (
    AnalysisRun,
    Candidate,
    CheckIn,
    CollusionFinding,
    Exam,
    Incident,
    IntegrityReport,
    ResponseSheet,
    Seat,
    SeatAssignment,
    Variant,
)
from argus_api.deps import get_container, require
from argus_api.errors import Unprocessable
from argus_api.modules.common import audit, candidate_name, found, utcnow
from argus_api.security.authz import Perm, Principal

router = APIRouter(prefix="/api/v1", tags=["Hậu kiểm & phân tích"])


class ImportResult(ApiModel):
    imported: int
    errors: list[str]


def _parse_answers(raw: str, options: int) -> list[int]:
    raw = raw.strip().upper()
    tokens = list(raw.replace(";", ",").split(",")) if "," in raw or ";" in raw else list(raw)
    out = []
    for t in tokens:
        t = t.strip()
        if t in ("", "-", "_", "*", "X"):
            out.append(-1)
        elif t.isalpha() and len(t) == 1:
            out.append(ord(t) - 65)
        elif t.isdigit():
            out.append(int(t) - 1)
        else:
            raise ValueError(f"Ký tự đáp án không hợp lệ '{t}'")
        if out[-1] >= options:
            raise ValueError(f"Phương án '{t}' vượt quá số phương án ({options})")
    return out


@router.post("/exams/{exam_id}/responses/import", response_model=ImportResult)
async def import_responses(
    exam_id: uuid.UUID,
    file: UploadFile = File(...),
    p: Principal = Depends(require(Perm.ANALYTICS_RUN)),
    c: Container = Depends(get_container),
) -> ImportResult:
    """CSV: ma_thi_sinh, ma_de, dap_an (vd 'ABCD-A' hoặc '1,2,4,-,1'). Quy đổi về đề gốc trước khi lưu."""
    text = (await file.read()).decode("utf-8-sig", errors="replace")
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        raise Unprocessable("File rỗng")
    errors: list[str] = []
    imported = 0
    async with c.db.session(p.org_id) as s:
        exam = found(await s.get(Exam, exam_id), "Kỳ thi")
        if not exam.answer_key:
            raise Unprocessable("Kỳ thi chưa có đáp án đề gốc")
        variants = {
            v.code: v
            for v in (await s.scalars(select(Variant).where(Variant.exam_id == exam_id))).all()
        }
        cands = {x.code: x for x in (await s.scalars(select(Candidate))).all()}
        key = list(exam.answer_key)
        start = 1 if rows[0] and rows[0][0].strip().upper() not in cands else 0
        for idx, row in enumerate(rows[start:], start=start + 1):
            if len(row) < 3:
                errors.append(f"Dòng {idx}: thiếu cột")
                continue
            code, vcode, raw = row[0].strip().upper(), row[1].strip(), row[2]
            cand = cands.get(code)
            if cand is None:
                errors.append(f"Dòng {idx}: không có thí sinh {code}")
                continue
            var = variants.get(vcode)
            try:
                ans = _parse_answers(raw, exam.option_count)
                canon = canonicalize(
                    ans, var.question_order if var else None, var.option_maps if var else None
                )
            except (ValueError, IndexError) as exc:
                errors.append(f"Dòng {idx}: {exc}")
                continue
            if len(canon) != len(key):
                errors.append(f"Dòng {idx}: có {len(canon)} câu, đề có {len(key)} câu")
                continue
            score = float(sum(1 for a, k in zip(canon, key, strict=True) if a == k))
            stmt = pg_insert(ResponseSheet).values(
                org_id=p.org_id,
                exam_id=exam_id,
                candidate_id=cand.id,
                variant_id=var.id if var else None,
                answers_raw=raw[:2000],
                answers_canonical=canon,
                score=score,
            )
            await s.execute(
                stmt.on_conflict_do_update(
                    index_elements=["exam_id", "candidate_id"],
                    set_={
                        "answers_raw": raw[:2000],
                        "answers_canonical": canon,
                        "score": score,
                        "variant_id": var.id if var else None,
                    },
                )
            )
            imported += 1
        await audit(
            c,
            s,
            p,
            "analytics.responses_imported",
            "exam",
            exam_id,
            {"imported": imported, "errors": len(errors)},
        )
    return ImportResult(imported=imported, errors=errors[:200])


class CollusionIn(ApiModel):
    alpha: float = Field(0.01, gt=0, lt=0.5)
    min_wrong_matches: int = Field(3, ge=0, le=100)
    scope: str = Field(
        "neighbors",
        pattern="^(all|same_room|neighbors)$",
        description="Giới hạn cặp kiểm định (giả thuyết không gian)",
    )
    neighbor_distance_m: float = Field(2.5, gt=0, le=10)


@router.post("/exams/{exam_id}/collusion")
async def run_collusion(
    exam_id: uuid.UUID,
    body: CollusionIn,
    p: Principal = Depends(require(Perm.ANALYTICS_RUN)),
    c: Container = Depends(get_container),
) -> dict[str, Any]:
    async with c.db.session(p.org_id) as s:
        exam = found(await s.get(Exam, exam_id), "Kỳ thi")
        sheets = (
            await s.scalars(select(ResponseSheet).where(ResponseSheet.exam_id == exam_id))
        ).all()
        if len(sheets) < 10:
            raise Unprocessable("Cần ít nhất 10 bài làm để phân tích thống kê có ý nghĩa")
        ids = [str(x.candidate_id) for x in sheets]
        answers = np.array([x.answers_canonical for x in sheets], dtype=np.int64)
        # Vị trí ghế (nếu có) để giới hạn cặp kiểm định theo không gian
        pos: dict[str, tuple[uuid.UUID, float, float]] = {}
        for sa, seat in (
            await s.execute(
                select(SeatAssignment, Seat)
                .join(Seat, Seat.id == SeatAssignment.seat_id)
                .where(SeatAssignment.candidate_id.in_([x.candidate_id for x in sheets]))
            )
        ).all():
            pos[str(sa.candidate_id)] = (seat.room_id, seat.x_m, seat.y_m)
        mask = None
        if body.scope != "all":
            n = len(ids)
            mask = np.zeros((n, n), dtype=bool)
            for i in range(n):
                for j in range(i + 1, n):
                    a, b = pos.get(ids[i]), pos.get(ids[j])
                    if (
                        a
                        and b
                        and a[0] == b[0]
                        and (
                            body.scope == "same_room"
                            or math.dist(a[1:], b[1:]) <= body.neighbor_distance_m
                        )
                    ):
                        mask[i, j] = mask[j, i] = True
        run = AnalysisRun(
            org_id=p.org_id,
            exam_id=exam_id,
            kind="collusion",
            params=body.model_dump(),
            created_by=p.user_id,
        )
        s.add(run)
        await s.flush()
        result = await asyncio.to_thread(
            analyze_collusion,
            ids,
            answers,
            np.array(exam.answer_key),
            exam.option_count,
            alpha=body.alpha,
            min_wrong_matches=body.min_wrong_matches,
            pair_mask=mask,
        )
        top = result.findings[:200]
        for f in top:
            pa, pb = pos.get(f.a), pos.get(f.b)
            dist = round(math.dist(pa[1:], pb[1:]), 2) if pa and pb and pa[0] == pb[0] else None
            s.add(
                CollusionFinding(
                    org_id=p.org_id,
                    run_id=run.id,
                    candidate_a=uuid.UUID(f.a),
                    candidate_b=uuid.UUID(f.b),
                    matches=f.matches,
                    wrong_matches=f.wrong_matches,
                    expected=f.expected,
                    omega=f.omega,
                    p_value=f.p_value,
                    q_value=f.q_value,
                    seat_distance_m=dist,
                    flagged=f.flagged,
                )
            )
        graph = collusion_graph(result.flagged)
        run.status, run.finished_at = "DONE", utcnow()
        run.summary = {
            "pairs_tested": result.pairs_tested,
            "flagged": len(result.flagged),
            "graph": graph,
            "method": result.params,
        }
        await audit(
            c,
            s,
            p,
            "analytics.collusion_run",
            "exam",
            exam_id,
            {"run_id": str(run.id), "pairs": result.pairs_tested, "flagged": len(result.flagged)},
        )
        return {"run_id": str(run.id), **run.summary}


@router.get("/exams/{exam_id}/collusion/latest")
async def latest_collusion(
    exam_id: uuid.UUID,
    p: Principal = Depends(require(Perm.ANALYTICS_RUN)),
    c: Container = Depends(get_container),
) -> dict[str, Any]:
    async with c.db.session(p.org_id) as s:
        run = found(
            await s.scalar(
                select(AnalysisRun)
                .where(AnalysisRun.exam_id == exam_id, AnalysisRun.kind == "collusion")
                .order_by(AnalysisRun.created_at.desc())
                .limit(1)
            ),
            "Lần phân tích",
        )
        rows = (
            await s.scalars(
                select(CollusionFinding)
                .where(CollusionFinding.run_id == run.id)
                .order_by(CollusionFinding.omega.desc())
                .limit(100)
            )
        ).all()
        names: dict[uuid.UUID, tuple[str, str]] = {}
        for cid in {r.candidate_a for r in rows} | {r.candidate_b for r in rows}:
            cand = await s.get(Candidate, cid)
            if cand:
                names[cid] = (cand.code, await candidate_name(c, s, cand))
        return {
            "run_id": str(run.id),
            "created_at": run.created_at,
            "summary": run.summary,
            "findings": [
                {
                    "a": str(r.candidate_a),
                    "a_code": names.get(r.candidate_a, ("?", ""))[0],
                    "a_name": names.get(r.candidate_a, ("", "?"))[1],
                    "b": str(r.candidate_b),
                    "b_code": names.get(r.candidate_b, ("?", ""))[0],
                    "b_name": names.get(r.candidate_b, ("", "?"))[1],
                    "matches": r.matches,
                    "wrong_matches": r.wrong_matches,
                    "expected": r.expected,
                    "omega": r.omega,
                    "p_value": r.p_value,
                    "q_value": r.q_value,
                    "seat_distance_m": r.seat_distance_m,
                    "flagged": r.flagged,
                }
                for r in rows
            ],
        }


def tier_of(p_max: float, confirmed: int, identity_ok: bool | None, collusion_flag: bool) -> str:
    if confirmed > 0 or identity_ok is False:
        return "RED"
    if collusion_flag or p_max >= 0.8:
        return "ORANGE"
    if p_max >= 0.5:
        return "YELLOW"
    return "GREEN"


@router.post("/sessions/{session_id}/integrity-report")
async def build_integrity_report(
    session_id: uuid.UUID,
    p: Principal = Depends(require(Perm.REPORT_EXPORT)),
    c: Container = Depends(get_container),
) -> dict[str, Any]:
    """Báo cáo liêm chính từng thí sinh — chỉ để con người xem xét, KHÔNG phải phán quyết (V.4)."""
    async with c.db.session(p.org_id) as s:
        assignments = (
            await s.scalars(
                select(SeatAssignment).where(
                    SeatAssignment.session_id == session_id, SeatAssignment.status != "CANCELLED"
                )
            )
        ).all()
        flagged_pairs = set()
        run = await s.scalar(
            select(AnalysisRun)
            .join(ResponseSheet, ResponseSheet.exam_id == AnalysisRun.exam_id)
            .where(ResponseSheet.session_id == session_id, AnalysisRun.kind == "collusion")
            .order_by(AnalysisRun.created_at.desc())
            .limit(1)
        )
        if run:
            for f in (
                await s.scalars(
                    select(CollusionFinding).where(
                        CollusionFinding.run_id == run.id, CollusionFinding.flagged
                    )
                )
            ).all():
                flagged_pairs |= {f.candidate_a, f.candidate_b}
        await s.execute(delete(IntegrityReport).where(IntegrityReport.session_id == session_id))
        counts = {"GREEN": 0, "YELLOW": 0, "ORANGE": 0, "RED": 0}
        for sa in assignments:
            p_max = (
                await s.scalar(
                    select(func.coalesce(func.max(Incident.p_cheat), 0.0)).where(
                        Incident.session_id == session_id, Incident.candidate_id == sa.candidate_id
                    )
                )
                or 0.0
            )
            confirmed = (
                await s.scalar(
                    select(func.count())
                    .select_from(Incident)
                    .where(
                        Incident.session_id == session_id,
                        Incident.candidate_id == sa.candidate_id,
                        Incident.status.in_(["CONFIRMED", "DECIDED", "UPHELD"]),
                    )
                )
                or 0
            )
            last_ci = await s.scalar(
                select(CheckIn)
                .where(CheckIn.seat_assignment_id == sa.id)
                .order_by(CheckIn.created_at.desc())
                .limit(1)
            )
            identity_ok = None if last_ci is None else last_ci.decision == "ACCEPTED"
            tier = tier_of(
                float(p_max), int(confirmed), identity_ok, sa.candidate_id in flagged_pairs
            )
            counts[tier] += 1
            s.add(
                IntegrityReport(
                    org_id=p.org_id,
                    session_id=session_id,
                    candidate_id=sa.candidate_id,
                    tier=tier,
                    p_max=float(p_max),
                    summary={
                        "confirmed_incidents": int(confirmed),
                        "identity_ok": identity_ok,
                        "collusion_flag": sa.candidate_id in flagged_pairs,
                    },
                )
            )
        await audit(c, s, p, "analytics.integrity_report", "exam_session", session_id, counts)
        return {"session_id": str(session_id), "tiers": counts, "candidates": len(assignments)}


@router.get("/sessions/{session_id}/integrity-report")
async def get_integrity_report(
    session_id: uuid.UUID,
    p: Principal = Depends(require(Perm.REPORT_EXPORT)),
    c: Container = Depends(get_container),
) -> list[dict[str, Any]]:
    async with c.db.session(p.org_id) as s:
        rows = (
            await s.execute(
                select(IntegrityReport, Candidate)
                .join(Candidate, Candidate.id == IntegrityReport.candidate_id)
                .where(IntegrityReport.session_id == session_id)
            )
        ).all()
        order = {"RED": 0, "ORANGE": 1, "YELLOW": 2, "GREEN": 3}
        out = [
            {
                "candidate_id": str(cand.id),
                "candidate_code": cand.code,
                "candidate_name": await candidate_name(c, s, cand),
                "tier": r.tier,
                "p_max": round(r.p_max, 4),
                **r.summary,
            }
            for r, cand in rows
        ]
        return sorted(out, key=lambda x: (order[x["tier"]], -x["p_max"]))
