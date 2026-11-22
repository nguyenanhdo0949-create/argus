"""Quy tắc gom sự kiện thành vụ việc và xếp ưu tiên hàng đợi (Phần VI.8)."""

from __future__ import annotations

import math
from datetime import datetime

from argus_contracts import BEHAVIOR_META, Behavior, Severity

#: Hệ số thời gian của độ "tươi" (giây) và mức thưởng chờ tối đa
FRESHNESS_TAU_S = 600.0
WAIT_BONUS_MAX = 0.5
WAIT_BONUS_FULL_AFTER_S = 120.0


def priority(severity: Severity, p_cheat: float, opened_at: datetime, now: datetime) -> float:
    """priority = w_mức × P × e^(−tuổi/τ) + thưởng_chờ(tuổi)

    - Thành phần đầu ưu tiên vụ nghiêm trọng, xác suất cao, mới xảy ra.
    - Thưởng chờ tăng tuyến tính tới WAIT_BONUS_MAX sau 2 phút → vụ việc cũ không bị "bỏ đói".
    """
    age = max(0.0, (now - opened_at).total_seconds())
    fresh = severity.weight * max(p_cheat, 0.05) * math.exp(-age / FRESHNESS_TAU_S)
    wait = WAIT_BONUS_MAX * min(age / WAIT_BONUS_FULL_AFTER_S, 1.0)
    return fresh + wait


def max_severity(behaviors: list[str]) -> Severity:
    order = [Severity.LOW, Severity.MEDIUM, Severity.HIGH, Severity.CRITICAL]
    best = Severity.LOW
    for b in behaviors:
        sev = BEHAVIOR_META[Behavior(b)].default_severity
        if order.index(sev) > order.index(best):
            best = sev
    return best


def should_merge(last_event_at: datetime, event_at: datetime, gap_s: float) -> bool:
    return (event_at - last_event_at).total_seconds() <= gap_s
