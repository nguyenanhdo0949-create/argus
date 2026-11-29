"""Phân bổ tốc độ xử lý khung giữa các camera dùng chung một Edge — "đổ nước" có trọng số + phản hồi (P6.3).

Camera i nhận tốc độ (khung/giây)

    r_i = clamp(w_i·λ, lo_i, hi_i)

với "mực nước" λ chung: mọi camera được nâng đều theo trọng số tới khi chạm tốc độ mong muốn hi_i — công bằng
max-min theo TỐC ĐỘ (mọi phòng cùng độ phân giải thời gian; phòng đông người, nhiều ROI không bị giám sát thưa hơn).
Phòng đang có sự kiện nghi vấn mở được trọng số cao hơn. λ bị chặn bởi hai giới hạn:

1. Ngân sách bộ suy luận: Σ c_i·r_i ≤ U, với c_i là thời gian THỰC SỰ giữ GPU/ORT của một khung (không tính chờ).
2. Trần phản hồi (AIMD): đo ở P6.3, khi đủ GPU thì nút thắt chuyển sang phần xử lý Python (GIL), giải mã, hay máy
   hạ xung nhiệt — không mô hình hóa trước được. Mỗi cửa sổ, nếu có camera không đạt ≥ `lag_ratio` tốc độ được cấp
   ⇒ trần = `decrease`·λ hiện tại; nếu mọi camera đạt ⇒ trần tăng thêm `increase` (khung/s) tới khi gỡ hẳn.

Cạn kiệt (ngay cả sàn lo_i cũng vượt U) ⇒ chia tỷ lệ sàn; `overloaded` bật khi có camera dưới tốc độ mong muốn.
"""

from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Demand:
    key: str
    cost_s: float  # giây giữ bộ suy luận cho mỗi khung
    hi: float  # tốc độ mong muốn (khung/s)
    lo: float = 0.5  # sàn phủ sóng
    weight: float = 1.0  # ưu tiên


def water_level(demands: list[Demand], budget: float) -> float:
    """Mực nước λ lớn nhất thỏa ngân sách (∞ nếu mọi camera đạt hi; 0 nếu ngay cả sàn đã vượt)."""
    ds = _clean(demands)

    def load(lam: float) -> float:
        return sum(d.cost_s * min(d.hi, max(d.lo, d.weight * lam)) for d in ds)

    if not ds or load(math.inf) <= budget:
        return math.inf
    if sum(d.cost_s * d.lo for d in ds) >= budget:
        return 0.0
    lo_l, hi_l = 0.0, max(d.hi / d.weight for d in ds)
    for _ in range(60):  # tải đơn điệu theo λ ⇒ chia đôi hội tụ
        mid = (lo_l + hi_l) / 2
        if load(mid) <= budget:
            lo_l = mid
        else:
            hi_l = mid
    return lo_l


def _clean(demands: list[Demand]) -> list[Demand]:
    return [
        Demand(
            d.key,
            max(d.cost_s, 1e-4),
            max(d.hi, 1e-3),
            max(0.0, min(d.lo, d.hi)),
            max(d.weight, 1e-3),
        )
        for d in demands
    ]


def water_fill(
    demands: list[Demand], budget: float, lam_cap: float = math.inf
) -> tuple[dict[str, float], bool]:
    """→ (tốc độ từng camera, quá tải). `lam_cap`: trần mực nước từ vòng phản hồi."""
    if not demands:
        return {}, False
    ds = _clean(demands)
    lam = water_level(ds, budget)
    if lam == 0.0:
        floor = sum(d.cost_s * d.lo for d in ds)
        k = budget / floor if floor > 0 else 0.0
        return {d.key: d.lo * k for d in ds}, True
    lam = min(lam, lam_cap)
    rates = {d.key: min(d.hi, max(d.lo, d.weight * lam)) for d in ds}
    return rates, any(rates[d.key] < d.hi - 1e-9 for d in ds)


class RateAllocator:
    """Bộ phân bổ dùng chung cho mọi camera của một Edge (an toàn đa luồng)."""

    def __init__(
        self,
        budget: float = 0.9,
        floor_fps: float = 0.5,
        alpha: float = 0.2,
        refresh_s: float = 1.0,
        default_cost_s: float = 0.05,
        window_s: float = 3.0,
        lag_ratio: float = 0.85,
        decrease: float = 0.85,
        increase: float = 0.5,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.budget, self.floor_fps, self.alpha, self.refresh_s, self.default_cost_s = (
            budget,
            floor_fps,
            alpha,
            refresh_s,
            default_cost_s,
        )
        self.window_s, self.lag_ratio, self.decrease, self.increase = (
            window_s,
            lag_ratio,
            decrease,
            increase,
        )
        self._clock = clock
        self._lock = threading.Lock()
        self._cost: dict[str, float] = {}
        self._want: dict[str, tuple[float, float]] = {}  # key → (hi, trọng số)
        self._rates: dict[str, float] = {}
        self._count: dict[str, int] = {}
        self._dirty, self._at, self._fb_at = True, 0.0, clock()
        self._cap = math.inf  # trần mực nước từ phản hồi
        self.overloaded = False

    def register(self, key: str, hi: float, weight: float = 1.0) -> None:
        with self._lock:
            self._want[key], self._dirty = (hi, weight), True

    def unregister(self, key: str) -> None:
        with self._lock:
            for d in (self._want, self._cost, self._rates, self._count):
                d.pop(key, None)
            self._dirty = True

    def set_weight(self, key: str, weight: float) -> None:
        with self._lock:
            if key in self._want and self._want[key][1] != weight:
                self._want[key], self._dirty = (self._want[key][0], weight), True

    def observe(self, key: str, cost_s: float) -> None:
        """Gọi sau MỖI khung đã xử lý: chi phí giữ bộ suy luận (EWMA) + đếm khung cho vòng phản hồi."""
        with self._lock:
            self._count[key] = self._count.get(key, 0) + 1
            if cost_s > 0:
                c = self._cost.get(key)
                self._cost[key] = (
                    cost_s if c is None else (1 - self.alpha) * c + self.alpha * cost_s
                )

    def _demands(self) -> list[Demand]:
        return [
            Demand(k, self._cost.get(k, self.default_cost_s), hi, min(self.floor_fps, hi), w)
            for k, (hi, w) in self._want.items()
        ]

    def _feedback(self, now: float) -> None:
        dt = now - self._fb_at
        if dt < self.window_s:
            return
        # chỉ xét camera có khung trong cửa sổ (camera mất kết nối không được kéo cả hệ thống xuống)
        lag = [
            k
            for k, r in self._rates.items()
            if self._count.get(k, 0) > 0 and self._count[k] / dt < self.lag_ratio * r
        ]
        if lag:
            ds = _clean(self._demands())
            current = min(water_level(ds, self.budget), self._cap)
            if math.isinf(current):
                current = max(d.hi / d.weight for d in ds)
            self._cap = max(self.floor_fps, self.decrease * current)
        elif not math.isinf(self._cap):
            self._cap += self.increase
            if self._want and self._cap >= max(hi / w for hi, w in self._want.values()):
                self._cap = math.inf
        self._count, self._fb_at, self._dirty = {}, now, True

    def rate(self, key: str) -> float:
        with self._lock:
            now = self._clock()
            self._feedback(now)
            if self._dirty or now - self._at >= self.refresh_s:
                self._rates, self.overloaded = water_fill(self._demands(), self.budget, self._cap)
                self._dirty, self._at = False, now
            return self._rates.get(key, self.floor_fps)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            cams = {
                k: {
                    "fps": round(self._rates.get(k, 0.0), 2),
                    "want_fps": hi,
                    "weight": w,
                    "infer_ms": round(1000 * self._cost.get(k, self.default_cost_s), 1),
                }
                for k, (hi, w) in self._want.items()
            }
            util = sum(
                self._rates.get(k, 0.0) * self._cost.get(k, self.default_cost_s) for k in self._want
            )
            return {
                "budget": self.budget,
                "infer_utilization": round(util, 3),
                "feedback_cap_fps": None if math.isinf(self._cap) else round(self._cap, 2),
                "overloaded": self.overloaded,
                "cameras": cams,
            }
