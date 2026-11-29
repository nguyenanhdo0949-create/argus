"""Lập lịch phát hiện vật thể trên vùng bàn/tay (ROI) — bài toán phân bổ ngân sách có ràng buộc.

Camera phòng 1080p nhìn 30–40 thí sinh: điện thoại chỉ ~15–30 px ⇒ phát hiện trên toàn khung hình
ở 640 px gần như vô dụng. Giải pháp: cắt vùng bàn/tay từng thí sinh, phóng lên 320 px rồi chạy
detector — nhưng GPU/CPU chỉ đủ cho K vùng mỗi khung. Ràng buộc:
  (1) ngân sách K vùng/khung;  (2) mỗi ghế được quét ít nhất mỗi `max_staleness_s` giây
  (đảm bảo phủ toàn phòng);  (3) ghế đáng ngờ (cúi đầu, tay khuất, vừa thấy vật) được quét dày hơn;
  (4) không quét lại một ghế trước `min_interval_s` (tránh dồn ngân sách).
Ưu tiên = 2·nghi_ngờ + độ_cũ/max_staleness; ghế quá hạn được ưu tiên tuyệt đối. Nếu K·FPS·max_staleness
< số ghế thì hệ suy giảm êm (vòng tròn theo độ cũ) và báo `coverage_ok = False` để hiện cảnh báo DORI.
"""

from __future__ import annotations

import math

import numpy as np

from argus_vision.types import (
    L_ELBOW,
    L_SHOULDER,
    L_WRIST,
    R_ELBOW,
    R_SHOULDER,
    R_WRIST,
    Box,
    Person,
)


class RoiScheduler:
    def __init__(
        self, budget: int = 6, max_staleness_s: float = 3.0, min_interval_s: float = 0.35
    ) -> None:
        self.budget, self.max_staleness_s, self.min_interval_s = (
            budget,
            max_staleness_s,
            min_interval_s,
        )
        self.last: dict[str, float] = {}
        self.coverage_ok = True

    def select(self, ts: float, suspicion: dict[str, float]) -> list[str]:
        scored = []
        overdue = 0
        for key, s in suspicion.items():
            age = ts - self.last[key] if key in self.last else math.inf
            if age < self.min_interval_s:
                continue
            stale = age >= self.max_staleness_s
            overdue += stale
            pri = (
                (100.0 if stale else 0.0)
                + 2.0 * min(1.0, max(0.0, s))
                + min(age, 10 * self.max_staleness_s) / self.max_staleness_s
            )
            scored.append((pri, key))
        scored.sort(reverse=True)
        chosen = [k for _, k in scored[: self.budget]]
        self.coverage_ok = overdue <= self.budget
        for k in chosen:
            self.last[k] = ts
        for k in [k for k in self.last if k not in suspicion]:
            self.last.pop(k)
        return chosen


def roi_for(
    person: Person | None, zone: np.ndarray | None, frame_w: int, frame_h: int, min_side: int = 96
) -> Box | None:
    """Vùng cần soi: thân dưới vai + hai tay + vùng bàn của ghế; mở rộng 15%, gần vuông."""
    xs: list[float] = []
    ys: list[float] = []
    if person is not None:
        b = person.box
        sh = [person.kp(i) for i in (L_SHOULDER, R_SHOULDER)]
        top = min((p[1] for p in sh if p), default=b.y1 + 0.25 * b.h)
        xs += [b.x1, b.x2]
        ys += [top, b.y2]
        for i in (L_WRIST, R_WRIST, L_ELBOW, R_ELBOW):
            p = person.kp(i, 0.25)
            if p:
                xs.append(p[0])
                ys.append(p[1])
    if zone is not None and len(zone):
        xs += [float(zone[:, 0].min()), float(zone[:, 0].max())]
        ys += [float(zone[:, 1].min()), float(zone[:, 1].max())]
    if not xs:
        return None
    x1, x2, y1, y2 = min(xs), max(xs), min(ys), max(ys)
    w, h = x2 - x1, y2 - y1
    side = max(w, h, min_side) * 1.15
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    box = Box(
        max(0.0, cx - side / 2),
        max(0.0, cy - side / 2),
        min(frame_w - 1.0, cx + side / 2),
        min(frame_h - 1.0, cy + side / 2),
    )
    return box if box.w >= 16 and box.h >= 16 else None
