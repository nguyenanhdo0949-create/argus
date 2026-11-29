"""Nhận lô sự kiện từ Edge → lưu idempotent → gom thành vụ việc (Phần VI.8).

Quy tắc then chốt:
1. Idempotent theo (event_id, ts_start): Edge gửi lại (store-and-forward) không tạo bản ghi trùng.
2. Chỉ nhận sự kiện của phòng do chính Edge đó phụ trách.
3. Chấp nhận sự kiện gửi TRỄ (Edge mất mạng) nếu ts_start nằm trong khung giờ ca thi và ca CHƯA
   niêm phong; sau khi niêm phong thì từ chối (khắc phục B5 của v1: không ghi vào ca đã đóng).
4. Gộp sự kiện cùng (thí sinh/ghế, nhóm hành vi) cách nhau ≤ merge_gap thành một vụ việc.
5. Chống bão cảnh báo: quá N vụ việc/thí sinh/5 phút ⇒ gắn vào vụ việc đang mở thay vì tạo mới.
6. Sự kiện cấp phòng (không ghế/thí sinh — vd V16 camera bị che) gộp thành vụ việc theo phòng.
7. Hành vi "mềm" (BehaviorMeta.gated) chỉ mở vụ việc khi P_c(t) ≥ alert_threshold của hồ sơ chính sách.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from argus_contracts import (
    BEHAVIOR_META,
    DetectionEvent,
    EventBatch,
    EventState,
    PolicyProfile,
    SessionStatus,
)
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from argus_api.db.models import (
    DetectionEventRow,
    Evidence,
    ExamSession,
    Incident,
    IncidentEvent,
    Room,
    RoomAllocation,
)
from argus_api.domain.incidents import max_severity, should_merge
from argus_api.domain.state_machines import INCIDENT_ACTIVE
from argus_api.services.bus import rt_subject
from argus_api.services.outbox import enqueue

ACCEPT_STATUSES = {SessionStatus.IN_PROGRESS, SessionStatus.PAUSED, SessionStatus.ENDED}
LATE_GRACE = timedelta(minutes=10)
MAX_CONTRIBUTIONS = 20


@dataclass
class IngestResult:
    accepted: int = 0
    duplicates: int = 0
    rejected: int = 0
    incidents_created: int = 0
    incidents_updated: int = 0
    suppressed: int = 0
    reasons: dict[str, int] = field(default_factory=dict)
    realtime: list[tuple[str, dict[str, Any]]] = field(default_factory=list)

    def reject(self, reason: str) -> None:
        self.rejected += 1
        self.reasons[reason] = self.reasons.get(reason, 0) + 1


def incident_payload(inc: Incident) -> dict[str, Any]:
    return {
        "id": str(inc.id),
        "session_id": str(inc.session_id),
        "room_id": str(inc.room_id),
        "seat_id": str(inc.seat_id) if inc.seat_id else None,
        "seat_label": inc.seat_label,
        "candidate_id": str(inc.candidate_id) if inc.candidate_id else None,
        "family": inc.family,
        "behaviors": list(inc.behaviors),
        "severity": inc.severity,
        "status": inc.status,
        "p_cheat": round(inc.p_cheat, 4),
        "event_count": inc.event_count,
        "opened_at": inc.opened_at.isoformat(),
        "last_event_at": inc.last_event_at.isoformat(),
    }


async def ingest_batch(
    session: AsyncSession,
    org_id: uuid.UUID,
    edge_id: uuid.UUID | None,
    batch: EventBatch,
    *,
    trusted_rooms: set[uuid.UUID] | None = None,
) -> IngestResult:
    """edge_id = None chỉ dành cho nguồn nội bộ đã xác thực (ứng dụng thi): phòng hợp lệ = trusted_rooms."""
    result = IngestResult()
    session_ids = {e.session_id for e in batch.events}
    sessions = {
        s.id: s
        for s in (
            await session.scalars(select(ExamSession).where(ExamSession.id.in_(session_ids)))
        ).all()
    }
    served_rooms = (
        set((await session.scalars(select(Room.id).where(Room.edge_node_id == edge_id))).all())
        if edge_id is not None
        else set(trusted_rooms or ())
    )
    allocations = {
        (a.session_id, a.room_id)
        for a in (
            await session.scalars(
                select(RoomAllocation).where(
                    RoomAllocation.session_id.in_(session_ids), RoomAllocation.status == "ACTIVE"
                )
            )
        ).all()
    }
    policies: dict[uuid.UUID, PolicyProfile] = {}

    # Tuần tự hóa việc gộp vụ việc của cùng (ca, phòng) giữa các giao dịch đồng thời (Edge gửi lại khi hết thời gian
    # chờ, nhiều Edge phủ một phòng lớn, nhiều worker). Khóa tư vấn lấy THEO THỨ TỰ ĐÃ SẮP ⇒ không có vòng chờ — trước
    # đây mỗi lô khóa vụ việc theo thứ tự sự kiện của nó ⇒ deadlock (đo ở load test P6.3) — và hai lô không thể cùng
    # thấy "chưa có vụ việc mở" rồi cùng tạo vụ việc trùng.
    rooms_to_lock = sorted(
        {
            (str(e.session_id), str(e.room_id))
            for e in batch.events
            if e.room_id in served_rooms and (e.session_id, e.room_id) in allocations
        }
    )
    for sid, rid in rooms_to_lock:
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
            {"k": f"ingest:{sid}:{rid}"},
        )

    for ev in sorted(batch.events, key=lambda e: (e.ts_start, e.seq)):
        sess = sessions.get(ev.session_id)
        if sess is None:
            result.reject("unknown_session")
            continue
        if ev.room_id not in served_rooms:
            result.reject("room_not_served_by_edge")
            continue
        if (ev.session_id, ev.room_id) not in allocations:
            result.reject("room_not_allocated")
            continue
        status = SessionStatus(sess.status)
        if status not in ACCEPT_STATUSES:
            result.reject(f"session_{status.value.lower()}")
            continue
        if not (sess.starts_at - LATE_GRACE <= ev.ts_start <= sess.ends_at + LATE_GRACE):
            result.reject("outside_session_window")
            continue

        inserted = await session.scalar(
            pg_insert(DetectionEventRow)
            .values(
                org_id=org_id,
                event_id=ev.event_id,
                ts_start=ev.ts_start,
                ts_end=ev.ts_end,
                session_id=ev.session_id,
                room_id=ev.room_id,
                seat_id=ev.seat_id,
                seat_label=ev.seat_label,
                candidate_id=ev.candidate_id,
                track_id=ev.track_id,
                behavior=ev.behavior.value,
                state=ev.state.value,
                confidence=ev.confidence,
                log_lr=ev.log_lr,
                p_candidate=ev.p_candidate,
                features=ev.features,
                evidence=[r.model_dump(mode="json") for r in ev.evidence],
                model_versions=ev.model_versions,
                edge_node_id=edge_id,
                seq=ev.seq,
            )
            .on_conflict_do_nothing(index_elements=["event_id", "ts_start"])
            .returning(DetectionEventRow.event_id)
        )
        if inserted is None:
            result.duplicates += 1
            continue
        result.accepted += 1

        policy = policies.get(sess.id)
        if policy is None:
            policy = PolicyProfile.model_validate(sess.policy_snapshot or {})
            policies[sess.id] = policy
        await _apply_to_incident(session, org_id, ev, policy, result)
    return result


async def _apply_to_incident(
    session: AsyncSession,
    org_id: uuid.UUID,
    ev: DetectionEvent,
    policy: PolicyProfile,
    result: IngestResult,
) -> None:
    meta = BEHAVIOR_META[ev.behavior]
    if ev.candidate_id:
        who = Incident.candidate_id == ev.candidate_id
    elif ev.seat_id:
        who = Incident.seat_id == ev.seat_id
    else:
        # Sự kiện cấp phòng (vd camera bị che/xoay — V16): vụ việc gắn với phòng, không gắn thí sinh
        who = (
            (Incident.room_id == ev.room_id)
            & Incident.candidate_id.is_(None)
            & Incident.seat_id.is_(None)
        )
    active = (
        await session.scalars(
            select(Incident)
            .where(
                Incident.session_id == ev.session_id,
                who,
                Incident.family == meta.family.value,
                Incident.status.in_([s.value for s in INCIDENT_ACTIVE]),
            )
            .order_by(Incident.last_event_at.desc())
            .limit(1)
            .with_for_update()
        )
    ).first()

    target: Incident | None = None
    if active is not None and (
        ev.state is not EventState.ACTIVE
        or should_merge(active.last_event_at, ev.ts_start, policy.incident_merge_gap_s)
    ):
        target = active
    elif ev.state is EventState.ACTIVE:
        recent = await session.scalar(
            select(func.count())
            .select_from(Incident)
            .where(
                Incident.session_id == ev.session_id,
                who,
                Incident.opened_at >= ev.ts_start - timedelta(minutes=5),
            )
        )
        if (recent or 0) >= policy.max_alerts_per_5min:
            target = (
                await session.scalars(
                    select(Incident)
                    .where(
                        Incident.session_id == ev.session_id,
                        who,
                        Incident.status.in_([s.value for s in INCIDENT_ACTIVE]),
                    )
                    .order_by(Incident.last_event_at.desc())
                    .limit(1)
                    .with_for_update()
                )
            ).first()
    elif active is None:
        return  # UPDATE/END của sự kiện mà vụ việc đã đóng → chỉ lưu sự kiện, không mở lại

    p = ev.p_candidate if ev.p_candidate is not None else ev.confidence
    contribution = {
        "event_id": str(ev.event_id),
        "behavior": ev.behavior.value,
        "state": ev.state.value,
        "at": ev.ts_start.isoformat(),
        "confidence": round(ev.confidence, 4),
        "log_lr": round(ev.log_lr, 3),
        "features": {
            k: v for k, v in ev.features.items() if isinstance(v, (int, float, str, bool))
        },
    }
    if target is None and meta.gated and p < policy.alert_threshold:
        # Hành vi mềm dưới ngưỡng P_c(t): sự kiện đã lưu (cộng dồn bằng chứng), chưa mở vụ việc
        result.suppressed += 1
        return
    created = False
    if target is None:
        target = Incident(
            org_id=org_id,
            session_id=ev.session_id,
            room_id=ev.room_id,
            seat_id=ev.seat_id,
            seat_label=ev.seat_label,
            candidate_id=ev.candidate_id,
            family=meta.family.value,
            behaviors=[ev.behavior.value],
            severity=meta.default_severity.value,
            p_cheat=p,
            max_confidence=ev.confidence,
            explanation={"contributions": [contribution]},
            event_count=1,
            opened_at=ev.ts_start,
            last_event_at=ev.ts_start,
        )
        session.add(target)
        await session.flush()
        created = True
    else:
        behaviors = list(dict.fromkeys([*target.behaviors, ev.behavior.value]))
        target.behaviors = behaviors
        target.severity = max_severity(behaviors).value
        target.p_cheat = max(target.p_cheat, p)
        target.max_confidence = max(target.max_confidence, ev.confidence)
        target.last_event_at = max(target.last_event_at, ev.ts_end or ev.ts_start)
        target.event_count += 1
        contribs = [*target.explanation.get("contributions", []), contribution][-MAX_CONTRIBUTIONS:]
        target.explanation = {**target.explanation, "contributions": contribs}

    await session.execute(
        pg_insert(IncidentEvent)
        .values(
            org_id=org_id,
            incident_id=target.id,
            event_id=ev.event_id,
            ts_start=ev.ts_start,
            behavior=ev.behavior.value,
        )
        .on_conflict_do_nothing()
    )
    if ev.evidence:
        keys = [r.storage_key for r in ev.evidence]
        for evd in (
            await session.scalars(select(Evidence).where(Evidence.storage_key.in_(keys)))
        ).all():
            if evd.incident_id is None:
                evd.incident_id = target.id

    payload = incident_payload(target)
    kind = "incident.created" if created else "incident.updated"
    if created:
        result.incidents_created += 1
    else:
        result.incidents_updated += 1
    enqueue(session, org_id, kind, {"incident": payload})
    msg = {"type": kind, "incident": payload}
    result.realtime.append((rt_subject(org_id, "room", ev.room_id), msg))
    result.realtime.append((rt_subject(org_id, "alerts"), msg))
    result.realtime.append((rt_subject(org_id, "session", ev.session_id), msg))


def is_late(ev: DetectionEvent, now: datetime) -> bool:
    return (now - ev.ts_start) > timedelta(minutes=2)
