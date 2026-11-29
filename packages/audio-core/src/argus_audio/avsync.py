"""Đồng bộ âm thanh – môi (thi từ xa): có tiếng nói mà môi thí sinh trước webcam không chuyển động
⇒ tiếng nói đến từ người khác/thiết bị ngoài khung hình (bằng chứng cho V15).

Đầu vào: xác suất tiếng nói (VAD) và chuỗi độ mở miệng (vd khoảng cách môi trên–dưới / chiều rộng
miệng từ Face Landmarker), cùng tần số lấy mẫu sau khi `resample_series`. Không cần nhận dạng giọng,
không lưu âm thanh — chỉ hai chuỗi số.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


def resample_series(
    x: np.ndarray, src_hz: float, dst_hz: float, duration_s: float | None = None
) -> np.ndarray:
    x = np.asarray(x, np.float64)
    duration_s = duration_s if duration_s is not None else len(x) / src_hz
    t_dst = np.arange(round(duration_s * dst_hz)) / dst_hz
    out: np.ndarray = np.interp(t_dst, np.arange(len(x)) / src_hz, x)
    return out


def _smooth(x: np.ndarray, n: int) -> np.ndarray:
    if n <= 1:
        return x
    return np.convolve(x, np.ones(n) / n, mode="same")


def mouth_motion(mouth_open: np.ndarray, rate_hz: float, smooth_s: float = 0.3) -> np.ndarray:
    """|d(độ mở miệng)/dt| làm mượt — môi đang nói dao động 3–8 Hz, môi im lặng gần như phẳng."""
    m = np.asarray(mouth_open, np.float64)
    v = np.abs(np.diff(m, prepend=m[:1])) * rate_hz
    return _smooth(v, round(smooth_s * rate_hz))


@dataclass(frozen=True)
class LipSync:
    valid: bool
    r: float
    speech_s: float
    motion_in_speech: float
    motion_in_silence: float
    off_camera: bool


def lip_sync(
    speech_p: np.ndarray,
    motion: np.ndarray,
    rate_hz: float,
    *,
    on: float = 0.5,
    min_speech_s: float = 2.0,
    r_max: float = 0.15,
    ratio_max: float = 1.25,
) -> LipSync:
    n = min(len(speech_p), len(motion))
    p, mv = np.asarray(speech_p[:n], np.float64), np.asarray(motion[:n], np.float64)
    speech = p >= on
    speech_s = float(speech.sum() / rate_hz)
    if n < 4 or np.std(mv) < 1e-9 or np.std(p) < 1e-9:
        return LipSync(False, float("nan"), speech_s, float("nan"), float("nan"), False)
    r = float(np.corrcoef(_smooth(p, round(0.3 * rate_hz)), mv)[0, 1])
    m_sp = float(mv[speech].mean()) if speech.any() else float("nan")
    m_si = float(mv[~speech].mean()) if (~speech).any() else float("nan")
    still = not np.isfinite(m_si) or m_sp <= ratio_max * max(m_si, 1e-9)
    off = speech_s >= min_speech_s and r < r_max and still
    return LipSync(True, round(r, 4), round(speech_s, 2), round(m_sp, 5), round(m_si, 5), bool(off))
