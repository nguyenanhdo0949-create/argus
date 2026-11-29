"""Phát hiện giọng thứ hai (thi từ xa — V15) bằng so khớp với hồ sơ giọng đăng ký lúc check-in.

Hai bộ chấm điểm dùng chung giao diện `Scorer`:
- `GaussianScorer` (mặc định, không cần mô hình): MFCC tĩnh c1..c19 của các khung có tiếng →
  Gaussian đường chéo (đường bao phổ ~ hình dạng thanh quản) + phân bố log-F0 của khung hữu thanh
  (cao độ giọng); điểm = −(KL đối xứng MFCC / số chiều + w·KL đối xứng log-F0) / (1 + w).
- `EmbeddingScorer`: cosine với tâm các vector nhúng của một bộ nhúng ngoài (vd ECAPA-TDNN ONNX).

Hiệu chuẩn theo TỪNG thí sinh: cắt giọng đăng ký thành các cửa sổ 1,5 s, chấm kiểu leave-one-out ⇒
phân bố điểm "cùng một người" (μ, σ) ⇒ z = (điểm − μ)/σ. Cửa sổ có z < −z_ngưỡng là "giọng khác".
Chỉ cảnh báo khi tổng thời lượng giọng khác ≥ min_other_s trong một đợt — một cửa sổ nhiễu lẻ không đủ.

Hồ sơ giọng là dữ liệu sinh trắc (nhóm C4): chỉ giữ trong bộ nhớ của máy biên/máy thi, không gửi về Core.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

import numpy as np

from argus_audio.features import dct_matrix, frame_signal, log_mel, pitch_track
from argus_audio.vad import SR, Segment


class Scorer(Protocol):
    name: str

    def prepare(self, audio: np.ndarray) -> Any: ...

    def pool(self, items: list[Any]) -> Any: ...

    def score(self, ref: Any, item: Any) -> float: ...


@dataclass(frozen=True)
class DiagGauss:
    mu: np.ndarray
    var: np.ndarray
    n: int


def _sym_kl(a: DiagGauss, b: DiagGauss, cap: float = 10.0) -> float:
    """KL đối xứng giữa hai Gaussian đường chéo, chia số chiều; chặn trên `cap` để một thành phần
    lệch bất thường (cửa sổ ngắn, ít khung hữu thanh) không áp đảo toàn bộ điểm."""
    d = (a.mu - b.mu) ** 2
    kl_ab = 0.5 * np.sum(b.var / a.var + d / a.var - 1.0 + np.log(a.var / b.var))
    kl_ba = 0.5 * np.sum(a.var / b.var + d / b.var - 1.0 + np.log(b.var / a.var))
    return float(min(cap, (kl_ab + kl_ba) / (2 * len(a.mu))))


@dataclass(frozen=True)
class VoiceStats:
    mfcc: np.ndarray  # (T, 19) khung có tiếng
    logf0: np.ndarray  # (K,) khung hữu thanh


@dataclass(frozen=True)
class VoiceModel:
    mfcc: DiagGauss
    f0: DiagGauss | None


class GaussianScorer:
    name = "mfcc-f0-gauss-kl-v2"

    def __init__(
        self,
        sr: int = SR,
        n_mfcc: int = 20,
        active_db: float = 35.0,
        var_floor: float = 1e-3,
        f0_weight: float = 1.0,
        voiced_min: float = 0.6,
    ) -> None:
        self.sr, self.n_mfcc, self.active_db, self.var_floor = sr, n_mfcc, active_db, var_floor
        self.f0_weight, self.voiced_min = f0_weight, voiced_min

    def prepare(self, audio: np.ndarray) -> VoiceStats:
        lm = log_mel(audio, self.sr, n_mels=40)
        if len(lm) == 0:
            return VoiceStats(np.zeros((0, self.n_mfcc - 1), np.float32), np.zeros(0))
        c = lm @ dct_matrix(40, self.n_mfcc).T
        # Bỏ khung gần như im lặng trong cửa sổ: năng lượng log-mel trung bình thấp hơn đỉnh > active_db
        energy = lm.mean(axis=1)
        keep = energy >= energy.max() - self.active_db * np.log(10) / 10
        f0, voicing = pitch_track(
            frame_signal(audio, int(0.04 * self.sr), int(0.01 * self.sr)), self.sr
        )
        return VoiceStats(c[keep, 1:], np.log(f0[voicing >= self.voiced_min]))

    def _fit(self, x: np.ndarray, floor: float) -> DiagGauss:
        x = x.reshape(len(x), -1)
        return DiagGauss(x.mean(axis=0), np.maximum(x.var(axis=0), floor), len(x))

    def _model(self, st: VoiceStats) -> VoiceModel:
        # σ(log F0) ≥ 0,05 (~0,85 bán cung): cửa sổ ngắn ít khung hữu thanh không có phương sai giả nhỏ
        f0 = self._fit(st.logf0, 0.0025) if len(st.logf0) >= 20 else None
        return VoiceModel(self._fit(st.mfcc, self.var_floor), f0)

    def pool(self, items: list[VoiceStats]) -> VoiceModel:
        return self._model(
            VoiceStats(np.vstack([i.mfcc for i in items]), np.concatenate([i.logf0 for i in items]))
        )

    def score(self, ref: VoiceModel, item: VoiceStats | VoiceModel) -> float:
        t = item if isinstance(item, VoiceModel) else self._model(item)
        d = _sym_kl(ref.mfcc, t.mfcc)
        if ref.f0 is None or t.f0 is None:
            return -d
        return -(d + self.f0_weight * _sym_kl(ref.f0, t.f0)) / (1 + self.f0_weight)


class EmbeddingScorer:
    """Bọc một bộ nhúng giọng bất kỳ: audio (16 kHz) → vector; điểm = cosine với tâm hồ sơ."""

    def __init__(self, embed: Callable[[np.ndarray], np.ndarray], name: str) -> None:
        self._embed, self.name = embed, name

    def prepare(self, audio: np.ndarray) -> np.ndarray:
        v = np.asarray(self._embed(audio), np.float64).ravel()
        return v / (np.linalg.norm(v) + 1e-12)

    def pool(self, items: list[np.ndarray]) -> np.ndarray:
        m = np.mean(items, axis=0)
        return m / (np.linalg.norm(m) + 1e-12)

    def score(self, ref: np.ndarray, item: np.ndarray) -> float:
        return float(np.dot(ref, item))


@dataclass
class VoiceProfile:
    scorer: str
    ref: Any
    mu: float
    sd: float
    windows: int
    speech_s: float


@dataclass(frozen=True)
class VoiceWindow:
    start_s: float
    end_s: float
    score: float
    z: float
    other: bool


@dataclass
class SecondVoiceFinding:
    start_s: float
    end_s: float
    other_s: float
    min_z: float
    mean_z: float
    windows: int
    confidence: float
    features: dict[str, float] = field(default_factory=dict)


class SecondVoiceDetector:
    def __init__(
        self,
        scorer: Scorer | None = None,
        *,
        sr: int = SR,
        window_s: float = 3.0,
        min_window_s: float = 2.5,
        z_threshold: float = 5.0,
        strong_z: float = 15.0,
        min_other_s: float = 4.5,
        merge_gap_s: float = 6.0,
        sd_floor: float = 0.05,
    ) -> None:
        """Ngưỡng mặc định chọn trên quần thể người nói tổng hợp (docs/evaluation/audio.md) theo ngân
        sách cảnh báo sai; PHẢI hiệu chỉnh lại trên giọng thật trước khi dùng cho kỳ thi thật."""
        self.scorer: Scorer = scorer or GaussianScorer(sr)
        self.sr = sr
        self.window_s, self.min_window_s = window_s, min_window_s
        self.z_threshold, self.strong_z = z_threshold, strong_z
        self.min_other_s, self.merge_gap_s = min_other_s, merge_gap_s
        self.sd_floor = sd_floor

    def windows(
        self, segments: list[Segment], hop_s: float | None = None
    ) -> list[tuple[float, float]]:
        """Cửa sổ dài window_s (đoạn cuối ≥ min_window_s mới chấm — cửa sổ quá ngắn nhiễu hơn hẳn)."""
        hop = hop_s or self.window_s
        out = []
        for seg in segments:
            t = seg.start_s
            while seg.end_s - t >= self.min_window_s:
                out.append((t, min(seg.end_s, t + self.window_s)))
                t += hop
        return out

    def _cut(self, audio: np.ndarray, span: tuple[float, float]) -> np.ndarray:
        return audio[int(span[0] * self.sr) : int(span[1] * self.sr)]

    def enroll(self, audio: np.ndarray, segments: list[Segment]) -> VoiceProfile:
        # Cửa sổ chồng lấn 50% ⇒ nhiều mẫu leave-one-out hơn cho ước lượng (μ, σ) ổn định
        spans = self.windows(segments, hop_s=self.window_s / 2)
        if len(spans) < 4:
            raise ValueError("Cần ≥ 4 cửa sổ giọng nói (khoảng 8 giây lời nói) để đăng ký giọng")
        items = [self.scorer.prepare(self._cut(audio, s)) for s in spans]
        loo = [
            self.scorer.score(self.scorer.pool(items[:i] + items[i + 1 :]), items[i])
            for i in range(len(items))
        ]
        mu, sd = float(np.mean(loo)), float(np.std(loo, ddof=1))
        return VoiceProfile(
            scorer=self.scorer.name,
            ref=self.scorer.pool(items),
            mu=mu,
            sd=max(sd, self.sd_floor * max(1.0, abs(mu))),
            windows=len(items),
            speech_s=round(sum(s.duration_s for s in segments), 2),
        )

    def assess(
        self, profile: VoiceProfile, audio: np.ndarray, segments: list[Segment], t0: float = 0.0
    ) -> list[VoiceWindow]:
        out = []
        for span in self.windows(segments):
            s = self.scorer.score(profile.ref, self.scorer.prepare(self._cut(audio, span)))
            z = (s - profile.mu) / profile.sd
            out.append(
                VoiceWindow(
                    round(t0 + span[0], 3),
                    round(t0 + span[1], 3),
                    round(s, 4),
                    round(z, 3),
                    z < -self.z_threshold,
                )
            )
        return out

    def findings(self, windows: list[VoiceWindow]) -> list[SecondVoiceFinding]:
        episodes: list[list[VoiceWindow]] = []
        for w in sorted((w for w in windows if w.other), key=lambda w: w.start_s):
            if episodes and w.start_s - episodes[-1][-1].end_s <= self.merge_gap_s:
                episodes[-1].append(w)
            else:
                episodes.append([w])
        out = []
        for ep in episodes:
            other_s = sum(w.end_s - w.start_s for w in ep)
            zs = np.array([w.z for w in ep])
            # Đủ lâu (≥ 2 cửa sổ) HOẶC một cửa sổ có bằng chứng rất mạnh (câu ngắn của người khác giới/khác hẳn giọng)
            if other_s < self.min_other_s and zs.min() > -self.strong_z:
                continue
            conf = float(np.clip(0.55 + 0.03 * (-np.median(zs) - self.z_threshold), 0.55, 0.97))
            out.append(
                SecondVoiceFinding(
                    ep[0].start_s,
                    ep[-1].end_s,
                    round(other_s, 2),
                    round(float(zs.min()), 2),
                    round(float(np.median(zs)), 2),
                    len(ep),
                    round(conf, 3),
                    {"z_threshold": self.z_threshold},
                )
            )
        return out
