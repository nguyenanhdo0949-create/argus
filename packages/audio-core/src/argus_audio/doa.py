"""Hướng nguồn âm (DOA) bằng GCC-PHAT / SRP-PHAT và ánh xạ sang ghế (phòng thi, Lớp L3).

Mô hình sóng phẳng (trường xa): nguồn ở hướng đơn vị u ⇒ tới mic i lúc t_i = −p_i·u / c, nên
độ trễ cặp τ_ij = t_i − t_j = −(p_i − p_j)·u / c. GCC-PHAT làm trắng phổ (chỉ giữ pha) nên đỉnh
tương quan sắc nét kể cả khi phòng vang. SRP-PHAT cộng giá trị GCC-PHAT của mọi cặp mic tại độ trễ
kỳ vọng cho từng góc trên lưới 1° và cộng dồn qua các khung có tiếng ⇒ ổn định hơn ước lượng từng cặp.

Một mảng mic chỉ cho HƯỚNG (không cho khoảng cách) ⇒ "chùm" ghế nằm trong ±tol quanh hướng; hai mảng
trở lên ⇒ giao các tia (bình phương tối thiểu) ⇒ điểm ⇒ ghế gần nhất. Mảng thẳng hàng có nhập nhằng
trước/sau (đối xứng gương) ⇒ giới hạn `sector` về phía phòng.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from itertools import combinations

import numpy as np

SPEED_OF_SOUND = 343.0


@dataclass(frozen=True)
class MicArray:
    positions: np.ndarray  # (M, 2) mét, trong hệ tọa độ của mảng

    @staticmethod
    def circular(n: int = 4, radius: float = 0.0325, start_deg: float = 45.0) -> MicArray:
        """Mặc định gần ReSpeaker USB 4-mic (bán kính ~32 mm)."""
        a = np.deg2rad(start_deg + 360.0 * np.arange(n) / n)
        return MicArray(np.stack([radius * np.cos(a), radius * np.sin(a)], axis=1))

    @staticmethod
    def linear(n: int = 2, spacing: float = 0.08) -> MicArray:
        x = (np.arange(n) - (n - 1) / 2) * spacing
        return MicArray(np.stack([x, np.zeros(n)], axis=1))

    @property
    def m(self) -> int:
        return len(self.positions)

    @property
    def pairs(self) -> list[tuple[int, int]]:
        return list(combinations(range(self.m), 2))

    def is_linear(self) -> bool:
        c = self.positions - self.positions.mean(axis=0)
        return bool(np.linalg.matrix_rank(c, tol=1e-6) < 2)

    def tdoa(self, azimuth_deg: np.ndarray | float) -> np.ndarray:
        """(cặp, góc) — độ trễ kỳ vọng (giây) cho từng góc."""
        az = np.deg2rad(np.atleast_1d(azimuth_deg))
        u = np.stack([np.cos(az), np.sin(az)], axis=0)  # (2, A)
        d = np.array([self.positions[i] - self.positions[j] for i, j in self.pairs])  # (P, 2)
        out: np.ndarray = -(d @ u) / SPEED_OF_SOUND
        return out


def gcc_phat(
    sig: np.ndarray, ref: np.ndarray, fs: int, *, max_tau: float | None = None, interp: int = 16
) -> float:
    """Độ trễ (giây) của sig so với ref; dương ⇒ sig đến muộn hơn."""
    n = len(sig) + len(ref)
    r = np.fft.rfft(sig, n) * np.conj(np.fft.rfft(ref, n))
    cc = np.fft.irfft(r / (np.abs(r) + 1e-12), n * interp)
    max_shift = n * interp // 2
    if max_tau is not None:
        max_shift = min(int(interp * fs * max_tau), max_shift)
    cc = np.concatenate([cc[-max_shift:], cc[: max_shift + 1]])
    return float((np.argmax(np.abs(cc)) - max_shift) / (interp * fs))


@dataclass(frozen=True)
class Doa:
    azimuth_deg: float
    confidence: float
    frames: int
    sharpness: float
    power: np.ndarray  # bản đồ SRP theo lưới góc


class SrpPhat:
    def __init__(
        self,
        array: MicArray,
        fs: int = 16_000,
        *,
        frame: int = 512,
        hop: int = 256,
        grid_deg: float = 1.0,
        interp: int = 8,
        band_hz: tuple[float, float] = (300.0, 4000.0),
        sector: tuple[float, float] | None = None,
        weighting: str = "onset",
    ) -> None:
        self.array, self.fs, self.frame, self.hop, self.interp = array, fs, frame, hop, interp
        self.weighting = weighting
        self.n_fft = 2 * frame
        grid = np.arange(0.0, 360.0, grid_deg)
        if sector is not None:  # chỉ xét các góc trong [lo, hi] (theo chiều tăng, quấn qua 360°)
            lo, hi = sector
            span = (hi - lo) % 360.0 or 360.0
            grid = grid[(grid - lo) % 360.0 <= span]
        self.grid = grid
        n_cc = self.n_fft * interp
        lags = np.rint(array.tdoa(grid) * fs * interp).astype(int)  # (P, A)
        self._idx = lags % n_cc
        f = np.fft.rfftfreq(self.n_fft, 1.0 / fs)
        self._band = (f >= band_hz[0]) & (f <= band_hz[1])
        self._win = np.hanning(frame).astype(np.float32)

    def frame_power(self, frames: np.ndarray) -> np.ndarray:
        """frames: (M, frame) một khung đa kênh → công suất SRP theo lưới góc."""
        x = np.fft.rfft(frames * self._win, self.n_fft, axis=1)
        out = np.zeros(len(self.grid))
        for k, (i, j) in enumerate(self.array.pairs):
            g = x[i] * np.conj(x[j])
            g = np.where(self._band, g / (np.abs(g) + 1e-12), 0.0)
            cc = np.fft.irfft(g, self.n_fft * self.interp)
            out += cc[self._idx[k]]
        return out

    def estimate(self, multi: np.ndarray, active: np.ndarray | None = None) -> Doa | None:
        """multi: (M, N). active: mặt nạ theo khung (True = có tiếng nói) hoặc None = mọi khung.

        Trọng số "khởi âm" (precedence effect): khung có năng lượng tăng mạnh so với khung trước được
        âm trực tiếp chi phối, khung sau đó lẫn nhiều phản xạ ⇒ w_t = clip(ΔdB_t / 6, 0, 1). Mô phỏng
        phòng 8×7×3 m, RT60 0,5 s: sai số trung vị 3,2° → 1,8°, p90 57° → 3,2° (mảng bán kính 10 cm).
        """
        if multi.shape[0] != self.array.m:
            raise ValueError("Số kênh khác số mic của mảng")
        n_frames = 1 + max(0, multi.shape[1] - self.frame) // self.hop
        maps, energy, keep = [], [], []
        for t in range(n_frames):
            seg = multi[:, t * self.hop : t * self.hop + self.frame]
            e = float(np.mean(seg**2))
            energy.append(10.0 * np.log10(e + 1e-12))
            ok = e > 1e-12 and (active is None or (t < len(active) and bool(active[t])))
            keep.append(ok)
            maps.append(self.frame_power(seg) if ok else None)
        used = int(sum(keep))
        if used == 0:
            return None
        if self.weighting == "onset":
            w = np.clip(np.diff(np.array(energy), prepend=energy[0]) / 6.0, 0.0, 1.0) * np.array(
                keep
            )
            if w.sum() < 1e-6:
                w = np.array(keep, float)
        else:
            w = np.array(keep, float)
        acc = sum(w[t] * maps[t] for t in range(n_frames) if keep[t] and w[t] > 0)
        k = int(np.argmax(acc))
        az = float(self.grid[k])
        if 0 < k < len(acc) - 1:  # nội suy parabol quanh đỉnh
            a, b, c = acc[k - 1], acc[k], acc[k + 1]
            den = a - 2 * b + c
            if abs(den) > 1e-12:
                az += float(0.5 * (a - c) / den) * float(self.grid[1] - self.grid[0])
        sharp = float((acc[k] - acc.mean()) / (acc.std() + 1e-12))
        conf = float(1.0 - np.exp(-max(0.0, sharp - 1.5) / 1.5))
        return Doa(az % 360.0, round(conf, 3), used, round(sharp, 3), acc / max(w.sum(), 1e-12))

    def frame_mask(self, speech_p: np.ndarray, vad_hop_s: float, on: float = 0.5) -> np.ndarray:
        """Chuyển xác suất VAD (theo bước VAD) sang mặt nạ theo khung SRP."""
        t = (
            np.arange(len(speech_p) * vad_hop_s * self.fs // self.hop + 1) * self.hop
            + self.frame / 2
        ) / self.fs
        idx = np.minimum((t / vad_hop_s).astype(int), len(speech_p) - 1)
        out: np.ndarray = np.asarray(speech_p)[idx] >= on
        return out


# ── Ánh xạ hướng → ghế ──
@dataclass(frozen=True)
class ArrayPose:
    x_m: float
    y_m: float
    heading_deg: float = (
        0.0  # hướng trục x của mảng trong hệ tọa độ phòng (độ, ngược chiều kim đồng hồ)
    )


def room_bearing(pose: ArrayPose, azimuth_deg: float) -> float:
    return (pose.heading_deg + azimuth_deg) % 360.0


def bearing_to(pose: ArrayPose, x: float, y: float) -> float:
    return float(np.degrees(np.arctan2(y - pose.y_m, x - pose.x_m)) % 360.0)


def _ang_diff(a: float, b: float) -> float:
    return abs((a - b + 180.0) % 360.0 - 180.0)


def seats_in_beam(
    pose: ArrayPose,
    azimuth_deg: float,
    seats: Iterable[tuple[str, float, float]],
    tol_deg: float = 12.0,
) -> list[tuple[str, float]]:
    """Các ghế nằm trong chùm ±tol quanh hướng ước lượng, sắp theo sai lệch góc."""
    b = room_bearing(pose, azimuth_deg)
    hits = [(sid, _ang_diff(bearing_to(pose, x, y), b)) for sid, x, y in seats]
    return sorted([(s, round(e, 2)) for s, e in hits if e <= tol_deg], key=lambda t: t[1])


def triangulate(observations: list[tuple[ArrayPose, float]]) -> tuple[float, float] | None:
    """Giao các tia hướng (≥ 2 mảng) theo bình phương tối thiểu; None nếu các tia gần song song."""
    if len(observations) < 2:
        return None
    a = np.zeros((2, 2))
    rhs = np.zeros(2)
    for pose, az in observations:
        th = np.deg2rad(room_bearing(pose, az))
        n = np.array([-np.sin(th), np.cos(th)])  # pháp tuyến của tia
        a += np.outer(n, n)
        rhs += np.outer(n, n) @ np.array([pose.x_m, pose.y_m])
    if np.linalg.cond(a) > 1e6:
        return None
    x, y = np.linalg.solve(a, rhs)
    return float(x), float(y)


def nearest_seat(
    xy: tuple[float, float], seats: Iterable[tuple[str, float, float]], max_dist_m: float = 1.2
) -> tuple[str, float] | None:
    best = min(
        ((sid, float(np.hypot(x - xy[0], y - xy[1]))) for sid, x, y in seats),
        key=lambda t: t[1],
        default=None,
    )
    return best if best is not None and best[1] <= max_dist_m else None
