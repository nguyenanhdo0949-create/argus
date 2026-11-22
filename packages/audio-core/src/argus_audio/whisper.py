"""Phát hiện thì thầm (R&D).

Thì thầm không rung dây thanh ⇒ không có tần số cơ bản F0 (độ hữu thanh thấp) nhưng vẫn giữ cấu trúc
formant và nhịp âm tiết (năng lượng dao động 2–8 Hz), mức âm nhỏ. Nhiễu nền đều (quạt, điều hòa) cũng
không có F0 nhưng phổ phẳng và năng lượng không dao động ⇒ bị loại bởi độ phẳng phổ và độ điều biến.

Đây là bộ quy tắc minh bạch thay cho bộ phân loại học máy khi chưa có dữ liệu gán nhãn; mọi ngưỡng
phải hiệu chỉnh trên ghi âm phòng thi thật theo giao thức dữ liệu (docs/data/protocol.md).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from argus_audio.features import (
    frame_signal,
    harmonicity,
    next_pow2,
    power_spectrum,
    rms_dbfs,
    spectral_flatness,
)
from argus_audio.vad import SR


@dataclass(frozen=True)
class WhisperStats:
    active_s: float
    unvoiced_ratio: float
    median_harmonicity: float
    median_flatness: float
    modulation_db: float
    level_dbfs: float
    whisper: bool
    voiced_speech: bool


def whisper_stats(
    audio: np.ndarray,
    sr: int = SR,
    *,
    frame_s: float = 0.04,
    hop_s: float = 0.01,
    rel_db: float = 6.0,
    h_voiced: float = 0.45,
    min_active_s: float = 0.4,
    voiced_median: float = 0.6,
    max_flatness: float = 0.3,
    min_modulation_db: float = 2.0,
    max_level_dbfs: float = -18.0,
    noise_floor_dbfs: float | None = None,
) -> WhisperStats:
    fl, hop = int(frame_s * sr), int(hop_s * sr)
    fr = frame_signal(audio, fl, hop)
    db = rms_dbfs(fr)
    floor = noise_floor_dbfs if noise_floor_dbfs is not None else float(np.percentile(db, 10))
    active = db >= max(floor + rel_db, -70.0)
    active_s = float(active.sum() * hop_s)
    if active_s < min_active_s:
        return WhisperStats(
            round(active_s, 3), 0.0, 0.0, 0.0, 0.0, round(float(np.max(db)), 1), False, False
        )
    n_fft = next_pow2(fl)
    h = harmonicity(fr[active], sr)
    flat = spectral_flatness(power_spectrum(fr[active], n_fft), sr, n_fft)
    unvoiced = float(np.mean(h < h_voiced))
    level = float(np.percentile(db[active], 90))
    modulation = float(np.std(db[active]))
    med_flat = float(np.median(flat))
    med_h = float(np.median(h))
    speechlike = med_flat <= max_flatness and modulation >= min_modulation_db
    # Trung vị độ hữu thanh tách hai lớp rõ hơn tỉ lệ khung vô thanh khi phòng vang:
    # giọng thường ≥ 0,8 (TTS 0,80; tổng hợp 0,98), thì thầm ≈ 0,35–0,45 (mô phỏng có vang)
    voiced = speechlike and med_h >= voiced_median
    whisper = speechlike and not voiced and level <= max_level_dbfs
    return WhisperStats(
        round(active_s, 3),
        round(unvoiced, 3),
        round(med_h, 3),
        round(med_flat, 3),
        round(modulation, 2),
        round(level, 1),
        bool(whisper),
        bool(voiced),
    )
