"""Đặc trưng âm thanh cơ bản bằng NumPy: khung, phổ công suất, mel, MFCC, độ phẳng phổ, độ hữu thanh.

Không phụ thuộc librosa/torchaudio để chạy gọn trên máy biên. Quy ước: tín hiệu float32 trong [-1, 1].
"""

from __future__ import annotations

from functools import cache

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

EPS = 1e-10


def frame_signal(x: np.ndarray, frame_len: int, hop: int) -> np.ndarray:
    """(T, frame_len) — khung chồng lấn; tín hiệu ngắn hơn 1 khung được đệm 0."""
    x = np.asarray(x, dtype=np.float32)
    if x.ndim != 1:
        raise ValueError("Cần tín hiệu một kênh")
    if len(x) < frame_len:
        x = np.pad(x, (0, frame_len - len(x)))
    return sliding_window_view(x, frame_len)[::hop]


def next_pow2(n: int) -> int:
    return 1 << max(0, int(n - 1).bit_length())


def power_spectrum(frames: np.ndarray, n_fft: int | None = None) -> np.ndarray:
    n_fft = n_fft or next_pow2(frames.shape[1])
    win = np.hanning(frames.shape[1]).astype(np.float32)
    spec = np.fft.rfft(frames * win, n=n_fft, axis=1)
    return (spec.real**2 + spec.imag**2) / n_fft


def hz_to_mel(f: np.ndarray | float) -> np.ndarray:
    return 2595.0 * np.log10(1.0 + np.asarray(f, dtype=np.float64) / 700.0)


def mel_to_hz(m: np.ndarray | float) -> np.ndarray:
    return 700.0 * (10.0 ** (np.asarray(m, dtype=np.float64) / 2595.0) - 1.0)


@cache
def mel_filterbank(
    sr: int, n_fft: int, n_mels: int = 40, fmin: float = 20.0, fmax: float | None = None
) -> np.ndarray:
    """Bộ lọc tam giác thang mel (HTK), (n_mels, n_fft//2 + 1)."""
    fmax = fmax or sr / 2
    hz = mel_to_hz(np.linspace(hz_to_mel(fmin), hz_to_mel(fmax), n_mels + 2))
    bins = np.fft.rfftfreq(n_fft, 1.0 / sr)
    fb = np.zeros((n_mels, len(bins)), np.float32)
    for m in range(n_mels):
        lo, c, hi = hz[m], hz[m + 1], hz[m + 2]
        fb[m] = np.maximum(0.0, np.minimum((bins - lo) / (c - lo), (hi - bins) / (hi - c)))
    return fb


@cache
def dct_matrix(n_in: int, n_out: int) -> np.ndarray:
    """DCT-II trực chuẩn (n_out, n_in)."""
    k = np.arange(n_out)[:, None]
    n = np.arange(n_in)[None, :]
    m = np.cos(np.pi * k * (2 * n + 1) / (2 * n_in)) * np.sqrt(2.0 / n_in)
    m[0] /= np.sqrt(2.0)
    out: np.ndarray = m.astype(np.float32)
    return out


def log_mel(
    x: np.ndarray, sr: int, n_mels: int = 40, win_s: float = 0.025, hop_s: float = 0.010
) -> np.ndarray:
    wl, hop = int(sr * win_s), int(sr * hop_s)
    n_fft = next_pow2(wl)
    p = power_spectrum(frame_signal(x, wl, hop), n_fft)
    out: np.ndarray = np.log(p @ mel_filterbank(sr, n_fft, n_mels).T + EPS)
    return out


def mfcc(
    x: np.ndarray,
    sr: int,
    n_mfcc: int = 20,
    n_mels: int = 40,
    win_s: float = 0.025,
    hop_s: float = 0.010,
) -> np.ndarray:
    """(T, n_mfcc) — c0 (năng lượng) ở cột 0."""
    out: np.ndarray = log_mel(x, sr, n_mels, win_s, hop_s) @ dct_matrix(n_mels, n_mfcc).T
    return out


def deltas(feat: np.ndarray, width: int = 2) -> np.ndarray:
    """Hệ số delta theo hồi quy (cửa sổ ±width khung)."""
    if len(feat) == 0:
        return feat
    pad = np.pad(feat, ((width, width), (0, 0)), mode="edge")
    num = sum(
        k * (pad[width + k : len(feat) + width + k] - pad[width - k : len(feat) + width - k])
        for k in range(1, width + 1)
    )
    out: np.ndarray = num / (2 * sum(k * k for k in range(1, width + 1)))
    return out


def spectral_flatness(
    power: np.ndarray, sr: int, n_fft: int, band: tuple[float, float] = (300.0, 6000.0)
) -> np.ndarray:
    """Trung bình nhân / trung bình cộng phổ trong dải — ≈1 với nhiễu trắng, ≈0 với âm có hài."""
    f = np.fft.rfftfreq(n_fft, 1.0 / sr)
    sel = (f >= band[0]) & (f <= min(band[1], sr / 2))
    p = power[:, sel] + EPS
    return np.exp(np.mean(np.log(p), axis=1)) / np.mean(p, axis=1)


def pitch_track(
    frames: np.ndarray, sr: int, f0_range: tuple[float, float] = (70.0, 400.0)
) -> tuple[np.ndarray, np.ndarray]:
    """(F0 Hz, độ hữu thanh 0..1) từng khung theo tự tương quan chuẩn hóa (Boersma 1993).

    Hiệu chỉnh ảnh hưởng của cửa sổ: r_x(τ)/r_w(τ); đỉnh trong vùng chu kỳ F0 cho độ hữu thanh (giọng
    nói thường > 0,5; thì thầm/nhiễu < 0,35) và vị trí đỉnh cho F0. Khung nên dài ≥ 2 chu kỳ F0 thấp
    nhất (≥ 30 ms với 70 Hz).
    """
    n = frames.shape[1]
    win = np.hanning(n).astype(np.float32)
    n_fft = next_pow2(2 * n)
    x = (frames - frames.mean(axis=1, keepdims=True)) * win
    ac = np.fft.irfft(np.abs(np.fft.rfft(x, n_fft, axis=1)) ** 2, n_fft, axis=1)[:, :n]
    acw = np.fft.irfft(np.abs(np.fft.rfft(win, n_fft)) ** 2, n_fft)[:n]
    lo, hi = int(sr / f0_range[1]), min(n - 1, int(sr / f0_range[0]))
    r = (ac[:, lo : hi + 1] / (ac[:, :1] + EPS)) / (acw[lo : hi + 1] / acw[0])
    strength = r.max(axis=1)
    # Tránh lỗi quãng tám (đỉnh ở 2T, 3T cao ngang đỉnh T): chọn đỉnh cục bộ ĐẦU TIÊN đạt ≥ 90% đỉnh lớn nhất
    rows = np.arange(len(r))
    k = np.argmax(r >= 0.9 * strength[:, None], axis=1)
    for _ in range(32):
        nxt = np.minimum(k + 1, r.shape[1] - 1)
        move = r[rows, nxt] > r[rows, k]
        if not move.any():
            break
        k = np.where(move, nxt, k)
    return sr / (lo + k).astype(np.float64), np.clip(strength, 0.0, 1.0)


def harmonicity(
    frames: np.ndarray, sr: int, f0_range: tuple[float, float] = (70.0, 400.0)
) -> np.ndarray:
    """Độ hữu thanh từng khung (xem `pitch_track`)."""
    return pitch_track(frames, sr, f0_range)[1]


def rms_dbfs(frames: np.ndarray) -> np.ndarray:
    return 10.0 * np.log10(np.mean(np.asarray(frames, np.float64) ** 2, axis=1) + EPS)
