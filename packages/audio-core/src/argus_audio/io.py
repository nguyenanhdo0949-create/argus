"""Đọc/ghi WAV PCM (thư viện chuẩn `wave`) và đổi tần số lấy mẫu (đa pha, SciPy)."""

from __future__ import annotations

import wave
from math import gcd
from pathlib import Path

import numpy as np
from scipy.signal import resample_poly


def read_wav(path: str | Path) -> tuple[np.ndarray, int]:
    """→ (kênh, mẫu) float32 trong [-1, 1], tần số lấy mẫu."""
    with wave.open(str(path), "rb") as w:
        ch, width, sr, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    if width == 2:
        x = np.frombuffer(raw, "<i2").astype(np.float32) / 32768.0
    elif width == 4:
        x = np.frombuffer(raw, "<i4").astype(np.float32) / 2147483648.0
    elif width == 3:
        b = np.frombuffer(raw, np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        x = (np.where(v >= 1 << 23, v - (1 << 24), v) / float(1 << 23)).astype(np.float32)
    elif width == 1:
        x = (np.frombuffer(raw, np.uint8).astype(np.float32) - 128.0) / 128.0
    else:
        raise ValueError(f"Không hỗ trợ WAV {8 * width} bit")
    return x.reshape(-1, ch).T.copy(), sr


def write_wav(path: str | Path, audio: np.ndarray, sr: int) -> None:
    a = np.atleast_2d(np.asarray(audio, np.float32))
    pcm = (np.clip(a, -1.0, 1.0) * 32767.0).astype("<i2").T.copy()
    with wave.open(str(path), "wb") as w:
        w.setnchannels(a.shape[0])
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def resample(x: np.ndarray, sr_in: int, sr_out: int) -> np.ndarray:
    if sr_in == sr_out:
        return np.asarray(x, np.float32)
    g = gcd(sr_in, sr_out)
    out: np.ndarray = resample_poly(x, sr_out // g, sr_in // g, axis=-1).astype(np.float32)
    return out


def load_mono_16k(path: str | Path) -> np.ndarray:
    x, sr = read_wav(path)
    return resample(x.mean(axis=0), sr, 16_000)
