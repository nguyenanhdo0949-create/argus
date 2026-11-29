"""Độ đồng thuận giữa hai người gán nhãn.

- κ Cohen theo từng hành vi trên lưới thời gian Δt (mặc định 1 s) × từng ghế: mỗi ô là "có/không có
  hành vi". κ = (p_o − p_e)/(1 − p_e) — hiệu chỉnh cho đồng ý ngẫu nhiên (Cohen 1960).
- F1 mức sự kiện: ghép nhãn của A và B bằng thuật toán Hungary với tIoU ≥ 0,5.
Mục tiêu theo giao thức: κ ≥ 0,7 cho mọi hành vi có đủ mẫu.
"""

from __future__ import annotations

import math

import numpy as np
from scipy.optimize import linear_sum_assignment

from argus_ml.labels import GroundTruth, GtEvent


def cohen_kappa(a: np.ndarray, b: np.ndarray) -> float:
    a, b = np.asarray(a).ravel(), np.asarray(b).ravel()
    if a.shape != b.shape or a.size == 0:
        raise ValueError("Hai dãy nhãn phải cùng độ dài và không rỗng")
    cats = np.union1d(a, b)
    po = float(np.mean(a == b))
    pe = float(sum(np.mean(a == c) * np.mean(b == c) for c in cats))
    if math.isclose(pe, 1.0):
        return float("nan")  # cả hai đều chỉ dùng một nhãn ⇒ κ không xác định
    return (po - pe) / (1.0 - pe)


def timeline(
    gt: GroundTruth, behavior: str, seats: list[str | None], dt: float = 1.0
) -> np.ndarray:
    n = max(1, math.ceil(gt.duration_s / dt))
    grid = np.zeros((len(seats), n), dtype=bool)
    index = {s: i for i, s in enumerate(seats)}
    for e in gt.events:
        if e.behavior != behavior or e.seat not in index:
            continue
        lo, hi = math.floor(e.t_start / dt), math.ceil(e.t_end / dt)
        grid[index[e.seat], max(0, lo) : min(n, hi)] = True
    return grid


def tiou(a: GtEvent, b: GtEvent) -> float:
    inter = max(0.0, min(a.t_end, b.t_end) - max(a.t_start, b.t_start))
    union = max(a.t_end, b.t_end) - min(a.t_start, b.t_start)
    return inter / union if union > 0 else 0.0


def event_f1(a: list[GtEvent], b: list[GtEvent], min_tiou: float = 0.5) -> float:
    if not a and not b:
        return float("nan")
    if not a or not b:
        return 0.0
    cost = np.ones((len(a), len(b)))
    for i, x in enumerate(a):
        for j, y in enumerate(b):
            if x.behavior == y.behavior and x.seat == y.seat:
                cost[i, j] = 1.0 - tiou(x, y)
    rows, cols = linear_sum_assignment(cost)
    tp = sum(1 for r, c in zip(rows, cols, strict=True) if 1.0 - cost[r, c] >= min_tiou)
    return 2 * tp / (len(a) + len(b))


def agreement(a: GroundTruth, b: GroundTruth, dt: float = 1.0) -> dict[str, dict[str, float]]:
    if abs(a.duration_s - b.duration_s) > dt:
        raise ValueError("Hai bản nhãn phải cùng một video (thời lượng khác nhau)")
    seats = sorted({e.seat for e in a.events + b.events}, key=lambda s: (s is not None, s or ""))
    out: dict[str, dict[str, float]] = {}
    for beh in sorted({e.behavior for e in a.events + b.events}):
        ga, gb = timeline(a, beh, seats, dt), timeline(b, beh, seats, dt)
        out[beh] = {
            "kappa": round(cohen_kappa(ga, gb), 4),
            "prevalence": round(float((ga | gb).mean()), 4),
            "event_f1": round(
                event_f1(
                    [e for e in a.events if e.behavior == beh],
                    [e for e in b.events if e.behavior == beh],
                ),
                4,
            ),
            "bins": int(ga.size),
        }
    return out
