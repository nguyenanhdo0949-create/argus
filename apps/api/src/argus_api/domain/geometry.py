"""Hình học phòng thi: homography (hiệu chuẩn camera ↔ sơ đồ) và mật độ điểm ảnh DORI.

Homography dùng thuật toán DLT có chuẩn hóa Hartley (ổn định số học) — Phần V.2.d.
DORI theo IEC 62676-4: Detect 25 · Observe 63 · Recognize 125 · Identify 250 (px/m) — Phần VI.11.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

Arr = npt.NDArray[np.float64]

DORI_LEVELS: list[tuple[str, float]] = [
    ("IDENTIFY", 250.0),
    ("RECOGNIZE", 125.0),
    ("OBSERVE", 63.0),
    ("DETECT", 25.0),
]


def _normalizer(pts: Arr) -> Arr:
    centroid = pts.mean(axis=0)
    mean_dist = np.sqrt(((pts - centroid) ** 2).sum(axis=1)).mean()
    s = math.sqrt(2) / mean_dist if mean_dist > 1e-12 else 1.0
    return np.array(
        [[s, 0, -s * centroid[0]], [0, s, -s * centroid[1]], [0, 0, 1]], dtype=np.float64
    )


def fit_homography(src: Arr, dst: Arr) -> Arr:
    """Ước lượng H sao cho dst ~ H · src (N ≥ 4 cặp điểm, không 3 điểm nào thẳng hàng)."""
    src, dst = np.asarray(src, dtype=np.float64), np.asarray(dst, dtype=np.float64)
    if src.shape != dst.shape or src.ndim != 2 or src.shape[1] != 2 or len(src) < 4:
        raise ValueError("Cần ít nhất 4 cặp điểm (x, y)")
    ts, td = _normalizer(src), _normalizer(dst)
    sh = (ts @ np.c_[src, np.ones(len(src))].T).T
    dh = (td @ np.c_[dst, np.ones(len(dst))].T).T
    rows = []
    for (x, y, _), (u, v, _) in zip(sh, dh, strict=True):
        rows.append([-x, -y, -1, 0, 0, 0, u * x, u * y, u])
        rows.append([0, 0, 0, -x, -y, -1, v * x, v * y, v])
    _, svals, vt = np.linalg.svd(np.asarray(rows))
    if svals[-2] < 1e-10:
        raise ValueError("Điểm hiệu chuẩn suy biến (thẳng hàng hoặc trùng nhau)")
    hn = vt[-1].reshape(3, 3)
    h = np.linalg.inv(td) @ hn @ ts
    out: Arr = h / h[2, 2]
    return out


def apply_homography(h: Arr, pts: Arr) -> Arr:
    """Chiếu điểm qua homography. Điểm nằm trên đường chân trời (w = 0) cho ±inf/NaN — bên gọi tự kiểm."""
    pts = np.asarray(pts, dtype=np.float64)
    ph = (h @ np.c_[pts, np.ones(len(pts))].T).T
    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        out: Arr = ph[:, :2] / ph[:, 2:3]
    return out


def reprojection_rmse(h: Arr, src: Arr, dst: Arr) -> float:
    """Sai số chiếu lại (mét). Hiệu chuẩn suy biến ⇒ +inf (KHÔNG trả NaN: so sánh NaN > ngưỡng luôn sai)."""
    err = apply_homography(h, src) - np.asarray(dst, dtype=np.float64)
    with np.errstate(over="ignore", invalid="ignore"):
        rmse = float(np.sqrt((err**2).sum(axis=1).mean()))
    return rmse if math.isfinite(rmse) else math.inf


def dori_level(ppm: float) -> str:
    for name, threshold in DORI_LEVELS:
        if ppm >= threshold:
            return name
    return "NONE"


@dataclass(frozen=True)
class Coverage:
    distance_m: float
    in_fov: bool
    ppm: float
    level: str


def seat_coverage(
    cam_x: float,
    cam_y: float,
    cam_yaw_deg: float,
    hfov_deg: float,
    px_h: int,
    seat_x: float,
    seat_y: float,
) -> Coverage:
    """Mật độ điểm ảnh tại một ghế: W(d) = 2·d·tan(HFOV/2), PPM = px / W(d)."""
    dx, dy = seat_x - cam_x, seat_y - cam_y
    d = max(0.3, math.hypot(dx, dy))
    rel = (math.degrees(math.atan2(dy, dx)) - cam_yaw_deg + 180.0) % 360.0 - 180.0
    width = 2.0 * d * math.tan(math.radians(hfov_deg) / 2.0)
    ppm = px_h / width
    in_fov = abs(rel) <= hfov_deg / 2.0
    return Coverage(round(d, 3), in_fov, round(ppm, 1), dori_level(ppm) if in_fov else "NONE")


def seat_grid(
    rows: int,
    cols: int,
    *,
    spacing_x: float,
    spacing_y: float,
    origin_x: float,
    origin_y: float,
    aisles_after_cols: list[int],
    aisle_width: float,
) -> list[tuple[int, int, float, float]]:
    """Sinh tọa độ ghế (row, col, x, y) trên lưới có lối đi dọc sau các cột chỉ định."""
    seats: list[tuple[int, int, float, float]] = []
    for r in range(rows):
        for c in range(cols):
            shift = sum(aisle_width for a in aisles_after_cols if c > a)
            seats.append(
                (
                    r,
                    c,
                    round(origin_x + c * spacing_x + shift, 3),
                    round(origin_y + r * spacing_y, 3),
                )
            )
    return seats


def row_label(r: int) -> str:
    """0→A, 25→Z, 26→AA…"""
    label = ""
    r += 1
    while r:
        r, rem = divmod(r - 1, 26)
        label = chr(65 + rem) + label
    return label
