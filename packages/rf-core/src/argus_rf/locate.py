"""Định vị thiết bị từ RSSI nhiều cảm biến.

Mô hình suy hao log-khoảng cách: RSSI(d) = P0 − 10·n·log10(d/d0) + X, X ~ N(0, σ²) (che khuất
log-chuẩn). Ước lượng hợp lý cực đại TRONG MIỀN dB: tìm x cực tiểu Σ (r_i − RSSI(‖x − s_i‖))² — đúng
mô hình nhiễu hơn so với đổi RSSI sang khoảng cách rồi giải trilateration hình học (nhiễu khoảng cách
không đối xứng). Hiệp phương sai ≈ σ²(JᵀJ)⁻¹. Lọc Kalman (bước ngẫu nhiên — thiết bị trong phòng
thi hầu như đứng yên) làm mượt vị trí theo thời gian; ánh xạ vị trí → ghế gần nhất.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import least_squares


@dataclass(frozen=True)
class PathLoss:
    p0_dbm: float = -59.0  # RSSI ở 1 m (BLE điện thoại điển hình)
    n: float = 2.2  # số mũ suy hao trong nhà
    sigma_db: float = 5.0  # độ lệch chuẩn che khuất (sau khi lấy trung bình 1 s)
    d0: float = 1.0
    height_m: float = 0.8  # chênh độ cao cảm biến – thiết bị (khoảng cách 3D)

    def rssi(self, d: np.ndarray | float) -> np.ndarray:
        d3 = np.sqrt(np.asarray(d, np.float64) ** 2 + self.height_m**2)
        return self.p0_dbm - 10 * self.n * np.log10(np.maximum(d3, 0.1) / self.d0)

    def distance(self, rssi: np.ndarray | float) -> np.ndarray:
        d3 = self.d0 * 10 ** ((self.p0_dbm - np.asarray(rssi, np.float64)) / (10 * self.n))
        return np.sqrt(np.maximum(d3**2 - self.height_m**2, 0.0))


def fit_pathloss(distance_m: np.ndarray, rssi_dbm: np.ndarray, height_m: float = 0.8) -> PathLoss:
    """Hiệu chuẩn tại phòng: đặt thiết bị chuẩn ở các khoảng cách đã biết, hồi quy RSSI theo log10(d)."""
    d3 = np.sqrt(np.asarray(distance_m, np.float64) ** 2 + height_m**2)
    a = np.column_stack([np.ones(len(d3)), -10 * np.log10(d3)])
    coef, *_ = np.linalg.lstsq(a, np.asarray(rssi_dbm, np.float64), rcond=None)
    resid = np.asarray(rssi_dbm) - a @ coef
    return PathLoss(
        float(coef[0]),
        float(coef[1]),
        float(np.std(resid, ddof=2)) if len(d3) > 2 else 5.0,
        1.0,
        height_m,
    )


@dataclass(frozen=True)
class Fix:
    x: float
    y: float
    cov: np.ndarray  # 2×2
    sensors: int
    rmse_db: float

    @property
    def sigma_m(self) -> float:
        return float(np.sqrt(max(0.0, np.trace(self.cov)) / 2))


def locate(
    sensors: dict[str, tuple[float, float]],
    rssi: dict[str, float],
    model: PathLoss,
    bounds: tuple[float, float, float, float] | None = None,
    *,
    unknown_power: bool = True,
) -> Fix | None:
    """Cần ≥ 3 cảm biến nghe thấy thiết bị; bounds = (x0, y0, x1, y1) của phòng.

    unknown_power: với ≥ 4 cảm biến, ước lượng thêm độ lệch công suất b của thiết bị (công suất phát
    khác nhau giữa các máy, suy hao do người/túi che) — ẩn chung cho mọi cảm biến nên không làm lệch
    vị trí như khi giả định P0 cố định. 3 cảm biến: giữ P0 của mô hình (không đủ bậc tự do).
    """
    ids = [s for s in rssi if s in sensors]
    if len(ids) < 3:
        return None
    pos = np.array([sensors[s] for s in ids], np.float64)
    r = np.array([rssi[s] for s in ids], np.float64)
    w = 10 ** (r / 20)  # điểm xuất phát: trọng tâm có trọng số theo biên độ
    x0 = (pos * w[:, None]).sum(axis=0) / w.sum()
    lo = np.array(bounds[:2]) if bounds else np.full(2, -np.inf)
    hi = np.array(bounds[2:]) if bounds else np.full(2, np.inf)
    x0 = np.clip(x0, lo + 1e-3, hi - 1e-3) if bounds else x0
    with_b = unknown_power and len(ids) >= 4
    if with_b:
        x0 = np.r_[x0, 0.0]
        lo, hi = np.r_[lo, -25.0], np.r_[hi, 15.0]

    def resid(p: np.ndarray) -> np.ndarray:
        b = p[2] if with_b else 0.0
        return r - (model.rssi(np.linalg.norm(pos - p[:2], axis=1)) + b)

    sol = least_squares(resid, x0, bounds=(lo, hi), method="trf")
    j = sol.jac
    try:
        cov = (model.sigma_db**2 * np.linalg.inv(j.T @ j))[:2, :2]
    except np.linalg.LinAlgError:
        cov = np.eye(2) * 100.0
    return Fix(float(sol.x[0]), float(sol.x[1]), cov, len(ids), float(np.sqrt(np.mean(sol.fun**2))))


class Kalman2D:
    """Bộ lọc Kalman bước ngẫu nhiên cho vị trí (x, y)."""

    def __init__(self, x: float, y: float, cov: np.ndarray, q_m2_per_s: float = 0.02) -> None:
        self.x = np.array([x, y], np.float64)
        self.p = np.array(cov, np.float64)
        self.q = q_m2_per_s
        self.t: float | None = None

    def update(self, fix: Fix, t: float) -> None:
        if self.t is not None:
            self.p = self.p + np.eye(2) * self.q * max(0.0, t - self.t)
        self.t = t
        r = fix.cov + np.eye(2) * 1e-6
        k = self.p @ np.linalg.inv(self.p + r)
        self.x = self.x + k @ (np.array([fix.x, fix.y]) - self.x)
        self.p = (np.eye(2) - k) @ self.p

    @property
    def sigma_m(self) -> float:
        return float(np.sqrt(max(0.0, np.trace(self.p)) / 2))


def nearest_seats(
    xy: tuple[float, float] | np.ndarray, seats: list[tuple[str, float, float]], k: int = 3
) -> list[tuple[str, float]]:
    d = [(s, float(np.hypot(x - xy[0], y - xy[1]))) for s, x, y in seats]
    return sorted(d, key=lambda t: t[1])[:k]
