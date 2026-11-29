"""Máy trạng thái ca thi và vụ việc (Phần VI.3). CSDL có trigger kiểm tra lại (phòng thủ 2 lớp)."""

from __future__ import annotations

from argus_contracts import IncidentStatus as I
from argus_contracts import SessionStatus as S

from argus_api.errors import InvalidTransition

SESSION_ACTIONS: dict[str, dict[S, S]] = {
    "schedule": {S.DRAFT: S.SCHEDULED},
    "open_checkin": {S.SCHEDULED: S.CHECK_IN},
    "start": {S.SCHEDULED: S.IN_PROGRESS, S.CHECK_IN: S.IN_PROGRESS},
    "pause": {S.IN_PROGRESS: S.PAUSED},
    "resume": {S.PAUSED: S.IN_PROGRESS},
    "end": {S.IN_PROGRESS: S.ENDED, S.PAUSED: S.ENDED},
    "seal": {S.ENDED: S.SEALED},
    "archive": {S.SEALED: S.ARCHIVED},
    "cancel": {S.DRAFT: S.CANCELLED, S.SCHEDULED: S.CANCELLED},
}

INCIDENT_ACTIONS: dict[str, dict[I, I]] = {
    "acknowledge": {I.OPEN: I.ACKNOWLEDGED},
    "confirm": {I.OPEN: I.CONFIRMED, I.ACKNOWLEDGED: I.CONFIRMED, I.ESCALATED: I.CONFIRMED},
    "dismiss": {I.OPEN: I.DISMISSED, I.ACKNOWLEDGED: I.DISMISSED, I.ESCALATED: I.DISMISSED},
    "escalate": {I.OPEN: I.ESCALATED, I.ACKNOWLEDGED: I.ESCALATED},
    "merge": {I.OPEN: I.MERGED, I.ACKNOWLEDGED: I.MERGED},
    "decide": {I.CONFIRMED: I.DECIDED},
    "appeal": {I.DECIDED: I.APPEALED},
    "uphold": {I.APPEALED: I.UPHELD},
    "overturn": {I.APPEALED: I.OVERTURNED},
    "close": {
        I.DECIDED: I.CLOSED,
        I.UPHELD: I.CLOSED,
        I.OVERTURNED: I.CLOSED,
        I.DISMISSED: I.CLOSED,
    },
}

INCIDENT_ACTIVE = frozenset({I.OPEN, I.ACKNOWLEDGED, I.ESCALATED})


def next_session_status(current: S, action: str) -> S:
    table = SESSION_ACTIONS.get(action)
    if table is None or current not in table:
        raise InvalidTransition(
            f"Không thể '{action}' khi ca thi đang ở trạng thái {current.value}"
        )
    return table[current]


def next_incident_status(current: I, action: str) -> I:
    table = INCIDENT_ACTIONS.get(action)
    if table is None or current not in table:
        raise InvalidTransition(
            f"Không thể '{action}' khi vụ việc đang ở trạng thái {current.value}"
        )
    return table[current]


def allowed_pairs(actions: dict[str, dict[S, S]] | dict[str, dict[I, I]]) -> set[tuple[str, str]]:
    """Tập cặp (cũ, mới) hợp lệ — dùng sinh trigger kiểm tra trong CSDL."""
    pairs: set[tuple[str, str]] = set()
    for table in actions.values():
        for src, dst in table.items():
            pairs.add((src.value, dst.value))
    return pairs
