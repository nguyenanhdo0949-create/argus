"""Phát hiện tiếng nói (VAD).

- `SileroVad`: Silero VAD v5 (MIT, ONNX ~2 MB) — khối 512 mẫu @16 kHz (32 ms) + 64 mẫu ngữ cảnh,
  trạng thái RNN [2, 1, 128]. Chạy CPU một luồng ≈ <1 ms/khối.
- `EnergyVad`: dự phòng khi thiếu mô hình — năng lượng so với nền nhiễu ước lượng (bách phân vị 10).
- `speech_segments`: chuyển xác suất từng khối thành đoạn tiếng nói với trễ (hysteresis), bỏ đoạn
  quá ngắn, gộp khoảng lặng ngắn — giống get_speech_timestamps của Silero.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np

from argus_audio.features import frame_signal, rms_dbfs

SR = 16_000


class Vad(Protocol):
    hop_s: float
    name: str

    def probs(self, audio: np.ndarray) -> np.ndarray: ...


class SileroVad:
    CHUNK = 512
    CONTEXT = 64
    hop_s = CHUNK / SR
    name = "silero-vad-v5"

    def __init__(self, model_path: str | Path, *, threads: int = 1) -> None:
        import onnxruntime as ort

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = threads
        opts.inter_op_num_threads = 1
        self._sess = ort.InferenceSession(
            str(model_path), sess_options=opts, providers=["CPUExecutionProvider"]
        )
        self._sr = np.array(SR, dtype=np.int64)
        self.reset()

    def reset(self) -> None:
        self._state = np.zeros((2, 1, 128), np.float32)
        self._ctx = np.zeros(self.CONTEXT, np.float32)

    def step(self, chunk: np.ndarray) -> float:
        """Một khối 512 mẫu (luồng thời gian thực) → xác suất có tiếng nói."""
        x = np.concatenate([self._ctx, np.asarray(chunk, np.float32)])[None, :]
        out, self._state = self._sess.run(None, {"input": x, "state": self._state, "sr": self._sr})
        self._ctx = x[0, -self.CONTEXT :]
        return float(out[0, 0])

    def probs(self, audio: np.ndarray) -> np.ndarray:
        audio = np.asarray(audio, np.float32)
        n = -(-len(audio) // self.CHUNK)
        audio = np.pad(audio, (0, n * self.CHUNK - len(audio)))
        self.reset()
        return np.array(
            [self.step(audio[i * self.CHUNK : (i + 1) * self.CHUNK]) for i in range(n)], np.float32
        )


class EnergyVad:
    hop_s = 512 / SR
    name = "energy-vad"

    def __init__(
        self, margin_db: float = 9.0, slope_db: float = 2.0, floor_dbfs: float = -70.0
    ) -> None:
        self.margin_db, self.slope_db, self.floor_dbfs = margin_db, slope_db, floor_dbfs

    def probs(self, audio: np.ndarray) -> np.ndarray:
        hop = int(self.hop_s * SR)
        db = rms_dbfs(frame_signal(audio, hop, hop))
        # Nền nhiễu = bách phân vị 10, nhưng không quá sát mức lời nói (bản ghi nói liên tục, ít khoảng lặng)
        noise = max(
            self.floor_dbfs, min(float(np.percentile(db, 10)), float(np.percentile(db, 95)) - 25.0)
        )
        return (1.0 / (1.0 + np.exp(-(db - noise - self.margin_db) / self.slope_db))).astype(
            np.float32
        )


@dataclass(frozen=True)
class Segment:
    start_s: float
    end_s: float
    mean_p: float

    @property
    def duration_s(self) -> float:
        return self.end_s - self.start_s


def speech_segments(
    probs: np.ndarray,
    hop_s: float,
    *,
    on: float = 0.5,
    off: float | None = None,
    min_speech_s: float = 0.25,
    min_silence_s: float = 0.30,
    pad_s: float = 0.03,
) -> list[Segment]:
    off = max(0.01, on - 0.15) if off is None else off
    total = len(probs) * hop_s
    raw: list[tuple[float, float]] = []
    start: float | None = None
    silence_at: float | None = None
    for i, p in enumerate(probs):
        t = i * hop_s
        if p >= on:
            if start is None:
                start = t
            silence_at = None
        elif start is not None and p < off:
            if silence_at is None:
                silence_at = t
            if t + hop_s - silence_at >= min_silence_s:
                if silence_at - start >= min_speech_s:
                    raw.append((start, silence_at))
                start = silence_at = None
    if start is not None:
        end = silence_at if silence_at is not None else total
        if end - start >= min_speech_s:
            raw.append((start, end))
    merged: list[list[float]] = []
    for s, e in raw:
        s, e = max(0.0, s - pad_s), min(total, e + pad_s)
        if merged and s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    out = []
    for s, e in merged:
        seg = probs[int(s / hop_s) : max(int(s / hop_s) + 1, int(np.ceil(e / hop_s)))]
        out.append(Segment(round(s, 3), round(e, 3), float(np.mean(seg))))
    return out


def load_vad(models_dir: str | Path | None) -> Vad:
    """Silero nếu có mô hình + onnxruntime; ngược lại VAD năng lượng (ghi rõ trong model_versions)."""
    if models_dir is not None:
        p = Path(models_dir) / "silero_vad.onnx"
        if p.exists():
            try:
                return SileroVad(p)
            except ImportError:
                pass
    return EnergyVad()
