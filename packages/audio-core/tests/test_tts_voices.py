"""Kiểm thử trên giọng đọc tổng hợp Windows SAPI (David — nam, Zira — nữ). Tự bỏ qua ngoài Windows.

Giọng tổng hợp ≠ giọng người thật: đây là kiểm tra tính đúng đầu-cuối (VAD → hồ sơ giọng → phát hiện),
không phải số đo độ chính xác (xem docs/evaluation/audio.md).
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest
from argus_audio import SecondVoiceDetector, SileroVad, speech_segments
from argus_audio.io import load_mono_16k
from argus_audio.sim import sapi_tts

MODEL = Path(__file__).resolve().parents[3] / "models" / "silero_vad.onnx"
TEXT = {
    "enroll": "Today I will take the final exam in computer science. I have read the rules and I understand "
    "that I must work alone without any help from other people.",
    "a": "The quick brown fox jumps over the lazy dog near the river bank.",
    "b": "Please answer question number seven before you move on to the next part of the test.",
    "c": "I will keep my eyes on my own paper and I will not talk to anyone until the exam is over.",
}

pytestmark = pytest.mark.skipif(
    sys.platform != "win32" or not MODEL.exists(), reason="cần Windows SAPI + Silero VAD"
)


@pytest.fixture(scope="module")
def clips(tmp_path_factory: pytest.TempPathFactory) -> dict[str, np.ndarray]:
    d = tmp_path_factory.mktemp("tts")
    out = {}
    for voice in ("Zira", "David"):
        for key, text in TEXT.items():
            p = d / f"{voice}_{key}.wav"
            if not sapi_tts(text, f"Microsoft {voice} Desktop", str(p)):
                pytest.skip("không tạo được giọng SAPI")
            out[f"{voice}_{key}"] = load_mono_16k(p)
    return out


def test_silero_vad_on_tts_speech(clips: dict[str, np.ndarray]) -> None:
    vad = SileroVad(MODEL)
    x = clips["David_a"]
    pad = np.zeros(16_000, np.float32)
    segs = speech_segments(vad.probs(np.concatenate([pad, x, pad])), vad.hop_s)
    assert segs and segs[0].start_s >= 0.9
    assert sum(s.duration_s for s in segs) == pytest.approx(len(x) / 16_000, rel=0.35)


def test_second_voice_on_tts(clips: dict[str, np.ndarray]) -> None:
    vad = SileroVad(MODEL)
    det = SecondVoiceDetector()

    def segs(x: np.ndarray):
        return speech_segments(vad.probs(x), vad.hop_s)

    enroll = np.concatenate([clips["Zira_enroll"], clips["Zira_c"]])  # đăng ký ≈ 13 s lời nói
    prof = det.enroll(enroll, segs(enroll))
    for key in ("Zira_a", "Zira_b"):
        assert det.findings(det.assess(prof, clips[key], segs(clips[key]))) == [], key
    for key in ("David_a", "David_b"):
        found = det.findings(det.assess(prof, clips[key], segs(clips[key])))
        assert len(found) == 1 and found[0].confidence > 0.8, key
