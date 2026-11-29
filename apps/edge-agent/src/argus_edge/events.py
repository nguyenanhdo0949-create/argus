"""Chuyển phát xạ của RoomAnalyzer thành DetectionEvent đúng hợp đồng Edge → Core."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from argus_contracts import DetectionEvent, EventState, EvidenceRef
from argus_contracts.ids import uuid7
from argus_vision.pipeline import RoomEmission, to_dt


def _jsonable(features: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in list(features.items())[:60]:
        if isinstance(v, bool | int | str) or v is None:
            out[k] = v
        elif isinstance(v, float):
            out[k] = round(v, 4)
        else:
            out[k] = str(v)[:200]
    return out


def to_event(
    em: RoomEmission,
    *,
    edge_node: str,
    seq: int,
    session_id: UUID,
    room_id: UUID,
    model_versions: dict[str, str],
    evidence: list[EvidenceRef] | None = None,
    state: EventState | None = None,
) -> DetectionEvent:
    st = state or em.state
    ts_end = (
        em.ts_end if em.ts_end is not None else (em.ts_start if st is EventState.ENDED else None)
    )
    return DetectionEvent(
        event_id=uuid7(),
        edge_node=edge_node,
        seq=seq,
        session_id=session_id,
        room_id=room_id,
        seat_id=em.seat_id,
        seat_label=em.seat_label,
        track_id=em.track_id,
        candidate_id=em.candidate_id,
        behavior=em.behavior,
        state=st,
        ts_start=to_dt(em.ts_start),
        ts_end=to_dt(ts_end) if ts_end is not None else None,
        confidence=max(0.0, min(1.0, em.confidence)),
        log_lr=em.log_lr,
        p_candidate=em.p_candidate,
        features=_jsonable(em.features),
        evidence=evidence or [],
        model_versions=model_versions,
    )
