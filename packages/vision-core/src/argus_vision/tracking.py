"""ByteTrack-lite — theo dõi đa đối tượng (Zhang et al., ECCV 2022) rút gọn cho phòng thi.

- Bộ lọc Kalman vận tốc hằng trên (cx, cy, a, h) như SORT/DeepSORT, nhưng bước thời gian TÍNH
  THEO GIÂY (khung hình có thể đến không đều khi Edge quá tải) — nhiễu quá trình tỉ lệ với dt.
- Liên kết hai tầng: phát hiện điểm cao ↔ mọi track; phát hiện điểm thấp ↔ track còn lại
  (giữ được người bị che khuất một phần — vd cúi xuống bàn).
- Gán tối ưu bằng thuật toán Hungary (scipy.optimize.linear_sum_assignment) trên chi phí 1 − IoU.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

import numpy as np
import numpy.typing as npt
from scipy.optimize import linear_sum_assignment

from argus_vision.types import Box, Person

Arr = npt.NDArray[np.float64]
REF_DT = 1.0 / 15.0  # bước tham chiếu của tham số nhiễu
W_POS, W_VEL = 1.0 / 20.0, 1.0 / 160.0


class TrackState(StrEnum):
    TENTATIVE = "TENTATIVE"
    CONFIRMED = "CONFIRMED"
    LOST = "LOST"
    REMOVED = "REMOVED"


def _xyah(b: Box) -> Arr:
    h = max(b.h, 1e-3)
    return np.array([b.cx, b.cy, b.w / h, h], dtype=np.float64)


class KalmanBox:
    def __init__(self, box: Box) -> None:
        z = _xyah(box)
        h = z[3]
        self.x: Arr = np.r_[z, np.zeros(4)]
        std = [
            2 * W_POS * h,
            2 * W_POS * h,
            1e-2,
            2 * W_POS * h,
            10 * W_VEL * h,
            10 * W_VEL * h,
            1e-5,
            10 * W_VEL * h,
        ]
        self.P: Arr = np.diag(np.square(std))

    def predict(self, dt: float) -> None:
        k = float(np.clip(dt / REF_DT, 0.05, 60.0))
        f = np.eye(8)
        f[:4, 4:] = np.eye(4) * k
        h = max(self.x[3], 1e-3)
        q = (
            np.square(
                [W_POS * h, W_POS * h, 1e-2, W_POS * h, W_VEL * h, W_VEL * h, 1e-5, W_VEL * h]
            )
            * k
        )
        self.x = f @ self.x
        self.P = f @ self.P @ f.T + np.diag(q)

    def update(self, box: Box) -> None:
        z = _xyah(box)
        h = max(self.x[3], 1e-3)
        r = np.diag(np.square([W_POS * h, W_POS * h, 1e-1, W_POS * h]))
        hm = np.eye(4, 8)
        s = hm @ self.P @ hm.T + r
        k = self.P @ hm.T @ np.linalg.inv(s)
        self.x = self.x + k @ (z - hm @ self.x)
        self.P = (np.eye(8) - k @ hm) @ self.P

    @property
    def box(self) -> Box:
        cx, cy, a, h = self.x[:4]
        h = max(h, 1.0)
        w = max(a, 0.05) * h
        return Box(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)


@dataclass(eq=False)
class Track:
    id: int
    kf: KalmanBox
    person: Person
    first_ts: float
    last_ts: float
    score: float
    hits: int = 1
    state: TrackState = TrackState.TENTATIVE
    keypoints: npt.NDArray[np.float32] = field(
        default_factory=lambda: np.zeros((17, 3), np.float32)
    )
    updated: bool = True

    @property
    def box(self) -> Box:
        return self.person.box if self.updated else self.kf.box

    @property
    def smoothed(self) -> Person:
        """Người với keypoint đã làm mượt EMA (giảm rung keypoint giữa các khung)."""
        return Person(self.box, self.score, self.keypoints)

    def absorb(self, p: Person, ts: float, alpha: float = 0.6) -> None:
        self.kf.update(p.box)
        self.person, self.score, self.last_ts, self.updated = p, p.score, ts, True
        self.hits += 1
        new = p.keypoints.astype(np.float32)
        vis_old, vis_new = self.keypoints[:, 2] >= 0.3, new[:, 2] >= 0.3
        both = vis_old & vis_new
        out = new.copy()
        out[both, :2] = alpha * new[both, :2] + (1 - alpha) * self.keypoints[both, :2]
        self.keypoints = out


def iou_matrix(a: list[Box], b: list[Box]) -> Arr:
    if not a or not b:
        return np.zeros((len(a), len(b)))
    ba = np.array([x.as_tuple() for x in a], dtype=np.float64)
    bb = np.array([x.as_tuple() for x in b], dtype=np.float64)
    ix = np.clip(
        np.minimum(ba[:, None, 2], bb[None, :, 2]) - np.maximum(ba[:, None, 0], bb[None, :, 0]),
        0,
        None,
    )
    iy = np.clip(
        np.minimum(ba[:, None, 3], bb[None, :, 3]) - np.maximum(ba[:, None, 1], bb[None, :, 1]),
        0,
        None,
    )
    inter = ix * iy
    area_a = (ba[:, 2] - ba[:, 0]) * (ba[:, 3] - ba[:, 1])
    area_b = (bb[:, 2] - bb[:, 0]) * (bb[:, 3] - bb[:, 1])
    out: Arr = inter / np.maximum(area_a[:, None] + area_b[None, :] - inter, 1e-9)
    return out


def associate(
    tracks: list[Track], dets: list[Person], min_iou: float
) -> tuple[list[tuple[int, int]], list[int], list[int]]:
    """Gán Hungary trên 1 − IoU, loại cặp có IoU < min_iou. Trả (cặp, track chưa gán, det chưa gán)."""
    if not tracks or not dets:
        return [], list(range(len(tracks))), list(range(len(dets)))
    iou = iou_matrix([t.kf.box for t in tracks], [d.box for d in dets])
    cost = 1.0 - iou
    cost[iou < min_iou] = 1e6
    rows, cols = linear_sum_assignment(cost)
    pairs = [(int(r), int(c)) for r, c in zip(rows, cols, strict=True) if cost[r, c] < 1e5]
    mt, md = {r for r, _ in pairs}, {c for _, c in pairs}
    return (
        pairs,
        [i for i in range(len(tracks)) if i not in mt],
        [j for j in range(len(dets)) if j not in md],
    )


class ByteTracker:
    def __init__(
        self,
        high: float = 0.5,
        low: float = 0.1,
        new_track: float = 0.55,
        n_init: int = 3,
        max_lost_s: float = 4.0,
    ) -> None:
        self.high, self.low, self.new_track = high, low, new_track
        self.n_init, self.max_lost_s = n_init, max_lost_s
        self.tracks: list[Track] = []
        self._next = 1
        self._last_ts: float | None = None

    def update(self, persons: list[Person], ts: float) -> list[Track]:
        dt = 0.0 if self._last_ts is None else max(0.0, ts - self._last_ts)
        first_frame = self._last_ts is None
        self._last_ts = ts
        for t in self.tracks:
            t.kf.predict(dt)
            t.updated = False

        high = [p for p in persons if p.score >= self.high]
        low = [p for p in persons if self.low <= p.score < self.high]
        pool = [t for t in self.tracks if t.state in (TrackState.CONFIRMED, TrackState.LOST)]
        pairs, u_trk, u_det = associate(pool, high, 0.2)
        for ti, di in pairs:
            pool[ti].absorb(high[di], ts)
            pool[ti].state = TrackState.CONFIRMED
        # Tầng 2: track xác nhận còn lại ↔ phát hiện điểm thấp (người bị che một phần)
        rest = [pool[i] for i in u_trk if pool[i].state is TrackState.CONFIRMED]
        pairs2, _, _ = associate(rest, low, 0.5)
        for ti, di in pairs2:
            rest[ti].absorb(low[di], ts)
        # Track tạm ↔ phát hiện điểm cao còn lại
        remaining = [high[j] for j in u_det]
        tentative = [t for t in self.tracks if t.state is TrackState.TENTATIVE]
        pairs3, u_tent, u_det3 = associate(tentative, remaining, 0.3)
        for ti, di in pairs3:
            t = tentative[ti]
            t.absorb(remaining[di], ts)
            if t.hits >= self.n_init:
                t.state = TrackState.CONFIRMED
        for ti in u_tent:
            tentative[ti].state = TrackState.REMOVED
        for di in u_det3:
            p = remaining[di]
            if p.score < self.new_track:
                continue
            t = Track(
                self._next,
                KalmanBox(p.box),
                p,
                ts,
                ts,
                p.score,
                keypoints=p.keypoints.astype(np.float32).copy(),
            )
            if first_frame:
                t.state = TrackState.CONFIRMED  # khung đầu: kích hoạt ngay như ByteTrack
            self._next += 1
            self.tracks.append(t)
        for t in self.tracks:
            if not t.updated and t.state is TrackState.CONFIRMED:
                t.state = TrackState.LOST
            if t.state is TrackState.LOST and ts - t.last_ts > self.max_lost_s:
                t.state = TrackState.REMOVED
        self.tracks = [t for t in self.tracks if t.state is not TrackState.REMOVED]
        return [t for t in self.tracks if t.state is TrackState.CONFIRMED and t.updated]

    def get(self, track_id: int) -> Track | None:
        return next((t for t in self.tracks if t.id == track_id), None)
