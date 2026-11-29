"""Hình học ghế trên ảnh và gán người ↔ ghế (Phần V.2.d của kế hoạch).

- Homography H (ảnh → sơ đồ phòng, mét) do hiệu chuẩn cung cấp; H⁻¹ chiếu ghế lên ảnh.
- Điểm neo cơ thể: điểm trên thân ở độ cao mặt bàn (giữa vai và hông) — điểm này nằm gần mặt
  phẳng bàn nên ánh xạ qua H cho sai số nhỏ, kể cả khi chân bị bàn che.
- Gán tối ưu toàn cục bằng thuật toán Hungary với cổng khoảng cách (≤ 0.55 × khoảng cách ghế),
  cộng TRỄ (hysteresis) theo thời gian để chống "nhảy ghế" khi người cúi/xoay.
- Camera chưa hiệu chuẩn: chế độ ghế ảo — mỗi track là một "ghế" (vẫn giám sát được hành vi,
  chỉ thiếu danh tính ghế/thí sinh; sự kiện khi đó gắn theo phòng).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from uuid import UUID

import numpy as np
import numpy.typing as npt
from argus_contracts import CameraConfig, SeatConfig
from scipy.optimize import linear_sum_assignment

from argus_vision.tracking import Track
from argus_vision.types import L_HIP, L_SHOULDER, R_HIP, R_SHOULDER, Person

Arr = npt.NDArray[np.float64]


def apply_h(h: Arr, pts: Arr) -> Arr:
    pts = np.asarray(pts, dtype=np.float64).reshape(-1, 2)
    ph = (h @ np.c_[pts, np.ones(len(pts))].T).T
    out: Arr = ph[:, :2] / ph[:, 2:3]
    return out


def shoulder_width(p: Person) -> float | None:
    ls, rs = p.kp(L_SHOULDER), p.kp(R_SHOULDER)
    if ls is None or rs is None:
        return None
    return math.hypot(ls[0] - rs[0], ls[1] - rs[1])


def body_anchor(p: Person) -> tuple[float, float]:
    """Điểm trên thân ở độ cao mặt bàn (ước lượng) — dùng chiếu xuống sơ đồ phòng."""
    ls, rs = p.kp(L_SHOULDER), p.kp(R_SHOULDER)
    lh, rh = p.kp(L_HIP), p.kp(R_HIP)
    if ls and rs:
        sx, sy = (ls[0] + rs[0]) / 2, (ls[1] + rs[1]) / 2
        if lh and rh:
            hx, hy = (lh[0] + rh[0]) / 2, (lh[1] + rh[1]) / 2
            return sx + 0.6 * (hx - sx), sy + 0.6 * (hy - sy)
        sw = math.hypot(ls[0] - rs[0], ls[1] - rs[1])
        return sx, sy + 0.9 * sw
    return p.box.cx, p.box.y1 + 0.6 * p.box.h


@dataclass
class SeatGeom:
    key: str
    label: str
    seat_id: UUID | None = None
    candidate_id: UUID | None = None
    seat_assignment_id: UUID | None = None
    room_xy: tuple[float, float] | None = None
    img_xy: tuple[float, float] | None = None
    zone: npt.NDArray[np.float32] | None = None  # đa giác vùng bàn/ghế trên ảnh
    neighbors: list[str] = field(default_factory=list)
    accommodation: dict[str, float] = field(default_factory=dict)
    virtual: bool = False


class SeatLayout:
    """Các ghế nhìn thấy được từ MỘT camera, cùng quan hệ láng giềng trong sơ đồ phòng."""

    def __init__(
        self,
        seats: dict[str, SeatGeom],
        h: Arr | None,
        spacing_m: float,
        frame_size: tuple[int, int],
    ) -> None:
        self.seats = seats
        self.h = h
        self.h_inv = np.linalg.inv(h) if h is not None else None
        self.spacing_m = spacing_m
        self.gate_m = 0.55 * spacing_m
        self.frame_size = frame_size

    @property
    def calibrated(self) -> bool:
        return self.h is not None

    @classmethod
    def from_config(
        cls,
        seats: list[SeatConfig],
        camera: CameraConfig,
        frame_size: tuple[int, int],
        neighbor_distance_m: float = 1.6,
        margin: float = 0.04,
    ) -> SeatLayout:
        w, hgt = frame_size
        xy = (
            np.array([[s.x_m, s.y_m] for s in seats], dtype=np.float64)
            if seats
            else np.zeros((0, 2))
        )
        if len(xy) >= 2:
            d = np.sqrt(((xy[:, None, :] - xy[None, :, :]) ** 2).sum(-1))
            np.fill_diagonal(d, np.inf)
            spacing = float(np.median(d.min(axis=1)))
        else:
            spacing = 1.2
        if camera.homography is None:
            return cls({}, None, spacing, frame_size)
        h = np.asarray(camera.homography, dtype=np.float64)
        h_inv = np.linalg.inv(h)
        out: dict[str, SeatGeom] = {}
        ring = np.array(
            [[math.cos(a), math.sin(a)] for a in np.linspace(0, 2 * math.pi, 12, endpoint=False)]
        ) * (0.42 * spacing)
        for i, s in enumerate(seats):
            p = apply_h(h_inv, xy[i])[0]
            if not (
                -margin * w <= p[0] <= (1 + margin) * w
                and -margin * hgt <= p[1] <= (1 + margin) * hgt
            ):
                continue  # ghế ngoài khung hình camera này
            zone = apply_h(h_inv, xy[i] + ring).astype(np.float32)
            neigh = [
                str(o.seat_id)
                for j, o in enumerate(seats)
                if j != i and math.dist(xy[i], xy[j]) <= neighbor_distance_m
            ]
            key = str(s.seat_id)
            out[key] = SeatGeom(
                key=key,
                label=s.label,
                seat_id=s.seat_id,
                candidate_id=s.candidate_id,
                seat_assignment_id=s.seat_assignment_id,
                room_xy=(s.x_m, s.y_m),
                img_xy=(float(p[0]), float(p[1])),
                zone=zone,
                neighbors=neigh,
                accommodation=dict(s.accommodation),
            )
        return cls(out, h, spacing, frame_size)

    def to_room(self, pt: tuple[float, float]) -> tuple[float, float] | None:
        if self.h is None:
            return None
        r = apply_h(self.h, np.array(pt))[0]
        return float(r[0]), float(r[1])


@dataclass
class Binding:
    seat_to_track: dict[str, int]
    track_to_seat: dict[int, str]
    intruders: dict[str, list[int]]
    unbound: list[int]


class SeatBinder:
    """Gán track ↔ ghế: Hungary + trễ thời gian (đổi người ngồi phải ổn định ≥ switch_s)."""

    def __init__(self, layout: SeatLayout, switch_s: float = 1.5, release_s: float = 3.0) -> None:
        self.layout = layout
        self.switch_s, self.release_s = switch_s, release_s
        self.current: dict[str, int] = {}
        self._last_seen: dict[str, float] = {}
        self._pending: dict[str, tuple[int, float]] = {}

    def _propose(self, tracks: list[Track]) -> tuple[dict[str, int], dict[int, tuple[str, float]]]:
        keys = list(self.layout.seats)
        if not keys or not tracks:
            return {}, {}
        seat_xy = np.array([self.layout.seats[k].room_xy for k in keys], dtype=np.float64)
        anchors = []
        for t in tracks:
            r = self.layout.to_room(body_anchor(t.smoothed))
            anchors.append(r if r is not None else (np.inf, np.inf))
        a = np.array(anchors, dtype=np.float64)
        d = np.sqrt(((a[:, None, :] - seat_xy[None, :, :]) ** 2).sum(-1))
        d[~np.isfinite(d)] = 1e6
        cost = d.copy()
        cost[d > self.layout.gate_m] = 1e6
        rows, cols = linear_sum_assignment(cost)
        prop = {keys[c]: tracks[r].id for r, c in zip(rows, cols, strict=True) if cost[r, c] < 1e5}
        # Ghế gần nhất của mọi track (để phát hiện người thừa trong vùng ghế)
        nearest = {
            tracks[i].id: (keys[int(d[i].argmin())], float(d[i].min())) for i in range(len(tracks))
        }
        return prop, nearest

    def update(self, tracks: list[Track], ts: float) -> Binding:
        if not self.layout.calibrated:
            return self._virtual(tracks)
        prop, nearest = self._propose(tracks)
        alive = {t.id for t in tracks}
        for key in self.layout.seats:
            cur = self.current.get(key)
            new = prop.get(key)
            if cur is not None and (
                new == cur or (new is None and cur in alive and self._still_near(cur, key, nearest))
            ):
                self._last_seen[key] = ts
                self._pending.pop(key, None)
                continue
            if new is None:
                if cur is not None and ts - self._last_seen.get(key, ts) > self.release_s:
                    self.current.pop(key, None)  # người đã rời ghế đủ lâu
                continue
            if cur is None:
                self.current[key] = new
                self._last_seen[key] = ts
                continue
            pend = self._pending.get(key)
            if pend is None or pend[0] != new:
                self._pending[key] = (new, ts)
            elif ts - pend[1] >= self.switch_s:
                self.current[key] = new
                self._last_seen[key] = ts
                self._pending.pop(key, None)
        # Một track chỉ được giữ một ghế: ưu tiên ghế có đề xuất hiện tại
        seen: dict[int, str] = {}
        for key, tid in sorted(self.current.items(), key=lambda kv: prop.get(kv[0]) != kv[1]):
            if tid in seen:
                self.current.pop(key)
            else:
                seen[tid] = key
        intruders: dict[str, list[int]] = {}
        unbound = []
        for t in tracks:
            if t.id in seen:
                continue
            unbound.append(t.id)
            near = nearest.get(t.id)
            if near and near[1] <= 0.8 * self.layout.spacing_m and near[0] in self.current:
                intruders.setdefault(near[0], []).append(t.id)
        return Binding(dict(self.current), seen, intruders, unbound)

    def _still_near(self, track_id: int, key: str, nearest: dict[int, tuple[str, float]]) -> bool:
        n = nearest.get(track_id)
        return n is not None and n[0] == key and n[1] <= 1.2 * self.layout.gate_m

    def _virtual(self, tracks: list[Track]) -> Binding:
        for t in tracks:
            key = f"T{t.id}"
            if key not in self.layout.seats:
                self.layout.seats[key] = SeatGeom(key=key, label=key, virtual=True)
        alive = {f"T{t.id}" for t in tracks}
        for key in [k for k in self.layout.seats if k not in alive]:
            self.layout.seats.pop(key)
        # Láng giềng ảo: theo khoảng cách ảnh (≤ 4 × bề rộng vai ≈ 1,6 m / 0,4 m)
        widths = [w for t in tracks if (w := shoulder_width(t.smoothed))]
        unit = float(np.median(widths)) if widths else 80.0
        pos = {f"T{t.id}": body_anchor(t.smoothed) for t in tracks}
        for key, p in pos.items():
            g = self.layout.seats[key]
            g.img_xy = p
            g.neighbors = [k for k, q in pos.items() if k != key and math.dist(p, q) <= 4.0 * unit]
        mapping = {f"T{t.id}": t.id for t in tracks}
        return Binding(mapping, {v: k for k, v in mapping.items()}, {}, [])
