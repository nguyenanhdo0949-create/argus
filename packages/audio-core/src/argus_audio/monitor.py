"""Ghép các khối âm thanh thành phát hiện theo chế độ thi.

- Phòng thi (HALL/CBT): mảng mic → hoạt động âm thanh trên kênh tổng (beam "delay-and-sum" 0°) →
  mỗi đoạn: hướng nguồn (SRP-PHAT) → ghế trong chùm hướng; phân loại thì thầm / nói thành tiếng.
  ⇒ V09 "trao đổi, thì thầm" gắn ghế (hành vi mềm: Core chỉ mở vụ việc khi P_c ≥ ngưỡng).
- Thi từ xa (REMOTE): VAD → so giọng với hồ sơ đăng ký (giọng thứ hai) + đồng bộ môi nếu có chuỗi
  độ mở miệng ⇒ V15 "giọng nói thứ hai".
Mặc định KHÔNG lưu âm thanh thô (Phần IV kế hoạch): chỉ trả về phát hiện + đặc trưng số.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

import numpy as np

from argus_audio.avsync import lip_sync, mouth_motion, resample_series
from argus_audio.doa import ArrayPose, MicArray, SrpPhat, seats_in_beam
from argus_audio.speaker import SecondVoiceDetector, VoiceProfile
from argus_audio.vad import SR, EnergyVad, Vad, speech_segments
from argus_audio.whisper import whisper_stats

FindingKind = Literal["talking", "whisper", "second_voice", "off_camera_speech"]


@dataclass
class AudioFinding:
    kind: FindingKind
    start_s: float
    end_s: float
    confidence: float
    azimuth_deg: float | None = None
    seats: list[tuple[str, float]] = field(default_factory=list)
    features: dict[str, float | int | bool | str] = field(default_factory=dict)


class HallAudioMonitor:
    def __init__(
        self,
        array: MicArray,
        pose: ArrayPose,
        seats: list[tuple[str, float, float]],
        *,
        fs: int = SR,
        vad: Vad | None = None,
        tol_deg: float = 12.0,
        sector: tuple[float, float] | None = None,
        min_activity_s: float = 0.4,
        min_doa_confidence: float = 0.3,
    ) -> None:
        self.array, self.pose, self.seats, self.fs = array, pose, seats, fs
        # Phòng thi yên tĩnh: VAD năng lượng nhạy với thì thầm hơn Silero (vốn học trên giọng hữu thanh)
        self.vad = vad or EnergyVad()
        self.srp = SrpPhat(array, fs, sector=sector)
        self.tol_deg, self.min_activity_s, self.min_doa_confidence = (
            tol_deg,
            min_activity_s,
            min_doa_confidence,
        )

    def analyze(self, multi: np.ndarray, t0: float = 0.0) -> list[AudioFinding]:
        ref = multi.mean(axis=0)
        probs = self.vad.probs(ref)
        out: list[AudioFinding] = []
        for seg in speech_segments(
            probs, self.vad.hop_s, min_speech_s=self.min_activity_s, min_silence_s=0.5
        ):
            a, b = int(seg.start_s * self.fs), int(seg.end_s * self.fs)
            ws = whisper_stats(
                ref[a:b], self.fs, noise_floor_dbfs=float(np.percentile(_db(ref, self.fs), 10))
            )
            if not (ws.whisper or ws.voiced_speech):
                continue  # tiếng động không giống lời nói (ghế kéo, ho, quạt)
            doa = self.srp.estimate(multi[:, a:b])
            seats = (
                seats_in_beam(self.pose, doa.azimuth_deg, self.seats, self.tol_deg)
                if doa is not None and doa.confidence >= self.min_doa_confidence
                else []
            )
            conf = (
                0.45
                + 0.25 * (doa.confidence if doa else 0.0)
                + (0.15 if ws.whisper else 0.05)
                + 0.1 * min(1.0, seg.duration_s / 3)
            )
            out.append(
                AudioFinding(
                    "whisper" if ws.whisper else "talking",
                    round(t0 + seg.start_s, 3),
                    round(t0 + seg.end_s, 3),
                    round(min(0.95, conf), 3),
                    round(doa.azimuth_deg, 1) if doa else None,
                    seats,
                    {
                        "vad": self.vad.name,
                        "unvoiced_ratio": ws.unvoiced_ratio,
                        "level_dbfs": ws.level_dbfs,
                        "doa_confidence": doa.confidence if doa else 0.0,
                        "doa_frames": doa.frames if doa else 0,
                    },
                )
            )
        return out


def _db(x: np.ndarray, fs: int, hop_s: float = 0.032) -> np.ndarray:
    hop = int(hop_s * fs)
    n = len(x) // hop
    if n == 0:
        return np.array([-120.0])
    return 10 * np.log10(np.mean(x[: n * hop].reshape(n, hop) ** 2, axis=1) + 1e-12)


class RemoteAudioMonitor:
    def __init__(
        self,
        vad: Vad,
        detector: SecondVoiceDetector | None = None,
        profile: VoiceProfile | None = None,
    ) -> None:
        self.vad, self.detector, self.profile = vad, detector or SecondVoiceDetector(), profile

    def analyze(
        self, mono: np.ndarray, t0: float = 0.0, mouth: tuple[np.ndarray, float] | None = None
    ) -> list[AudioFinding]:
        probs = self.vad.probs(mono)
        segs = speech_segments(probs, self.vad.hop_s)
        out: list[AudioFinding] = []
        if self.profile is not None:
            for f in self.detector.findings(self.detector.assess(self.profile, mono, segs, t0)):
                out.append(
                    AudioFinding(
                        "second_voice",
                        f.start_s,
                        f.end_s,
                        f.confidence,
                        features={
                            "other_s": f.other_s,
                            "min_z": f.min_z,
                            "mean_z": f.mean_z,
                            "scorer": self.profile.scorer,
                        },
                    )
                )
        if mouth is not None:
            series, rate = mouth
            dur = len(mono) / SR
            p10 = resample_series(probs, 1 / self.vad.hop_s, 10.0, dur)
            mv = mouth_motion(resample_series(series, rate, 10.0, dur), 10.0)
            ls = lip_sync(p10, mv, 10.0)
            if ls.off_camera:
                out.append(
                    AudioFinding(
                        "off_camera_speech",
                        round(t0 + segs[0].start_s, 3) if segs else t0,
                        round(t0 + segs[-1].end_s, 3) if segs else t0 + dur,
                        0.7,
                        features={
                            "lip_r": ls.r,
                            "speech_s": ls.speech_s,
                            "motion_ratio": round(
                                ls.motion_in_speech / max(ls.motion_in_silence, 1e-9), 3
                            ),
                        },
                    )
                )
        return out
