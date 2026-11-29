"""Kiểm thử gói âm thanh bằng tín hiệu mô phỏng (chạy mọi nền tảng, tất định theo seed)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from argus_audio import (
    ArrayPose,
    EnergyVad,
    HallAudioMonitor,
    MicArray,
    RemoteAudioMonitor,
    SecondVoiceDetector,
    Segment,
    SileroVad,
    SrpPhat,
    gcc_phat,
    lip_sync,
    mouth_motion,
    nearest_seat,
    seats_in_beam,
    speech_segments,
    triangulate,
    whisper_stats,
)
from argus_audio.features import (
    dct_matrix,
    harmonicity,
    mel_filterbank,
    pitch_track,
    power_spectrum,
    spectral_flatness,
)
from argus_audio.io import read_wav, resample, write_wav
from argus_audio.sim import add_noise, array_capture, fractional_delay, pink_noise, talker

SR = 16_000
MODELS = Path(__file__).resolve().parents[3] / "models"


def frames_of(x: np.ndarray, n: int = 640, hop: int = 160) -> np.ndarray:
    return np.lib.stride_tricks.sliding_window_view(x, n)[::hop]


# ── Đặc trưng ──
def test_dct_is_orthonormal_and_mel_bank_covers_spectrum() -> None:
    d = dct_matrix(40, 40)
    assert np.allclose(d @ d.T, np.eye(40), atol=1e-5)
    fb = mel_filterbank(SR, 512, 40)
    assert fb.shape == (40, 257)
    assert (fb.sum(axis=0)[5:250] > 0).all()  # mọi bin giữa dải đều thuộc ít nhất một bộ lọc


def test_pitch_harmonicity_and_flatness_separate_voiced_from_noise() -> None:
    rng = np.random.default_rng(0)
    t = np.arange(SR) / SR
    tone = (np.sin(2 * np.pi * 150 * t) + 0.5 * np.sin(2 * np.pi * 300 * t)).astype(np.float32)
    noise = rng.standard_normal(SR).astype(np.float32)
    f0, voicing = pitch_track(frames_of(tone), SR)
    assert np.median(f0) == pytest.approx(150, rel=0.03)
    assert np.median(voicing) > 0.9
    assert np.median(harmonicity(frames_of(noise), SR)) < 0.35
    p_tone, p_noise = power_spectrum(frames_of(tone), 1024), power_spectrum(frames_of(noise), 1024)
    assert (
        np.median(spectral_flatness(p_noise, SR, 1024))
        > 0.5
        > np.median(spectral_flatness(p_tone, SR, 1024))
    )


def test_wav_roundtrip_and_resample(tmp_path: Path) -> None:
    x = (0.5 * np.sin(2 * np.pi * 440 * np.arange(4800) / 48_000)).astype(np.float32)
    write_wav(tmp_path / "a.wav", np.stack([x, -x]), 48_000)
    y, sr = read_wav(tmp_path / "a.wav")
    assert sr == 48_000 and y.shape == (2, 4800)
    assert np.max(np.abs(y[0] - x)) < 1e-4
    assert len(resample(y[0], 48_000, 16_000)) == 1600


# ── VAD & phân đoạn ──
def test_segments_hysteresis_drops_blips_and_bridges_short_pauses() -> None:
    hop = 0.032
    p = np.zeros(200)
    p[20:60] = 0.9  # 1,28 s tiếng nói
    p[63:90] = 0.8  # khoảng lặng 96 ms ⇒ gộp
    p[120:124] = 0.95  # 128 ms ⇒ bỏ (quá ngắn)
    p[150:170] = 0.42  # giữa on/off: không bắt đầu đoạn mới
    segs = speech_segments(p, hop, on=0.5)
    assert len(segs) == 1
    assert segs[0].start_s == pytest.approx(20 * hop - 0.03, abs=1e-3)
    assert segs[0].end_s == pytest.approx(90 * hop + 0.03, abs=1e-3)


def _scene(rng: np.random.Generator) -> tuple[np.ndarray, list[tuple[float, float]]]:
    sil = np.zeros(SR, np.float32)
    a, b = talker(2.0, rng=rng, pause_p=0.0), talker(1.5, f0=210, tract=0.85, rng=rng, pause_p=0.0)
    x = np.concatenate([sil, a, sil, b, sil])
    return add_noise(x, 20, rng, ref_power=float(np.mean(a**2))), [(1.0, 3.0), (4.0, 5.5)]


@pytest.mark.parametrize(
    "make", [EnergyVad, lambda: SileroVad(MODELS / "silero_vad.onnx")], ids=["energy", "silero"]
)
def test_vad_finds_speech_regions(make) -> None:
    if make is not EnergyVad and not (MODELS / "silero_vad.onnx").exists():
        pytest.skip("thiếu models/silero_vad.onnx")
    x, truth = _scene(np.random.default_rng(1))
    vad = make()
    segs = speech_segments(vad.probs(x), vad.hop_s)
    for a, b in truth:
        covered = sum(max(0.0, min(b, s.end_s) - max(a, s.start_s)) for s in segs)
        assert covered / (b - a) > 0.85, (vad.name, a, b, segs)
    false_speech = sum(s.duration_s for s in segs) - sum(b - a for a, b in truth)
    assert false_speech < 0.5


# ── Hướng nguồn âm ──
@pytest.mark.parametrize("delay", [0.0, 1.3, -2.7, 4.25])
def test_gcc_phat_recovers_fractional_delay(delay: float) -> None:
    s = pink_noise(8000, np.random.default_rng(2))
    assert gcc_phat(fractional_delay(s, delay), s, SR) * SR == pytest.approx(delay, abs=0.06)


def test_srp_phat_anechoic_all_directions() -> None:
    rng = np.random.default_rng(3)
    arr = MicArray.circular(4, 0.1)
    srp = SrpPhat(arr, SR)
    s = pink_noise(SR, rng)
    for true_az in (0.0, 37.0, 135.0, 222.5, 300.0):
        u = np.array([np.cos(np.deg2rad(true_az)), np.sin(np.deg2rad(true_az))])
        multi = np.stack([fractional_delay(s, -float(p @ u) / 343.0 * SR) for p in arr.positions])
        doa = srp.estimate(multi)
        assert doa is not None
        assert abs((doa.azimuth_deg - true_az + 180) % 360 - 180) < 1.5, (true_az, doa.azimuth_deg)
        assert doa.confidence > 0.3


def test_srp_phat_in_reverberant_room_with_onset_weighting() -> None:
    """Phòng 8×7×3 m, RT60 0,5 s (nguồn ảnh bậc 3 + đuôi khuếch tán), mảng 4 mic bán kính 10 cm."""
    rng = np.random.default_rng(4)
    arr = MicArray.circular(4, 0.1)
    pose = ArrayPose(4.0, 0.3, 90.0)
    srp = SrpPhat(arr, SR, sector=(-90, 90))
    sig = talker(2.0, rng=rng)
    errs = []
    for sx, sy in ((2.0, 3.0), (6.5, 2.0), (1.0, 6.0), (5.5, 4.0)):
        cap = array_capture(
            sig,
            (sx, sy, 1.2),
            arr,
            center_xyz=(pose.x_m, pose.y_m, 2.5),
            heading_deg=pose.heading_deg,
            rt60=0.5,
            rng=rng,
        )
        doa = srp.estimate(cap)
        true_az = (np.degrees(np.arctan2(sy - pose.y_m, sx - pose.x_m)) - pose.heading_deg) % 360
        errs.append(abs((doa.azimuth_deg - true_az + 180) % 360 - 180))
    assert np.median(errs) < 5.0 and max(errs) < 12.0, errs


def test_beam_triangulation_and_nearest_seat() -> None:
    seats = [
        (f"{r}{c}", 1.0 + 1.2 * c, 1.5 + 1.1 * (ord(r) - 65)) for r in "ABCD" for c in range(5)
    ]
    left, right = ArrayPose(0.0, 0.0, 0.0), ArrayPose(7.0, 0.0, 90.0)
    target = next(s for s in seats if s[0] == "C2")
    az_left = np.degrees(np.arctan2(target[2] - left.y_m, target[1] - left.x_m)) - left.heading_deg
    az_right = (
        np.degrees(np.arctan2(target[2] - right.y_m, target[1] - right.x_m)) - right.heading_deg
    )
    beam = seats_in_beam(left, az_left, seats, tol_deg=4.0)
    assert beam[0][0] == "C2" and beam[0][1] < 1e-6
    xy = triangulate([(left, az_left + 1.0), (right, az_right - 1.0)])
    assert xy is not None
    assert nearest_seat(xy, seats) is not None and nearest_seat(xy, seats)[0] == "C2"
    assert triangulate([(left, 10.0), (left, 10.0)]) is None  # hai tia trùng nhau ⇒ không giao được


# ── Thì thầm ──
def test_whisper_vs_voiced_vs_fan_noise() -> None:
    rng = np.random.default_rng(5)
    pad = np.zeros(SR // 2, np.float32)

    def stats(sig: np.ndarray):
        x = np.concatenate([pad, sig, pad])
        return whisper_stats(add_noise(x, 25, rng, ref_power=float(np.mean(sig**2))))

    w = stats(talker(2.0, voiced=False, rng=rng) * 0.3)
    v = stats(talker(2.0, rng=rng))
    fan = whisper_stats(pink_noise(2 * SR, rng) * 0.05)
    assert w.whisper and not w.voiced_speech
    assert v.voiced_speech and not v.whisper
    assert not fan.whisper and not fan.voiced_speech


def test_hall_monitor_attributes_whisper_to_seat_beam() -> None:
    rng = np.random.default_rng(6)
    arr = MicArray.circular(4, 0.1)
    pose = ArrayPose(4.0, 0.3, 90.0)
    seats = [
        (f"{r}{c + 1}", 1.0 + 1.5 * c, 1.5 + 1.2 * i)
        for i, r in enumerate("ABCD")
        for c in range(5)
    ]
    src = next(s for s in seats if s[0] == "C2")
    whisper = np.concatenate(
        [
            np.zeros(SR, np.float32),
            talker(2.0, voiced=False, rng=rng) * 0.2,
            np.zeros(SR, np.float32),
        ]
    )
    cap = array_capture(
        whisper,
        (src[1], src[2], 1.1),
        arr,
        center_xyz=(pose.x_m, pose.y_m, 2.5),
        heading_deg=pose.heading_deg,
        rt60=0.4,
        rng=rng,
    )
    cap = add_noise(cap, 30, rng, ref_power=float(np.mean(cap**2)))
    found = HallAudioMonitor(arr, pose, seats, sector=(-90, 90)).analyze(cap, t0=100.0)
    assert len(found) == 1
    f = found[0]
    assert f.kind == "whisper" and 100.5 < f.start_s < 101.5
    assert "C2" in [s for s, _ in f.seats[:3]], f.seats


# ── Giọng thứ hai & đồng bộ môi ──
def _full(x: np.ndarray) -> list[Segment]:
    return [Segment(0.0, len(x) / SR, 1.0)]


def test_second_voice_detector_separates_speakers() -> None:
    rng = np.random.default_rng(7)
    det = SecondVoiceDetector()
    enroll = talker(9.0, f0=125, pause_p=0.0, rng=rng)
    with pytest.raises(ValueError):
        det.enroll(enroll[: 3 * SR], _full(enroll[: 3 * SR]))
    prof = det.enroll(enroll, _full(enroll))
    same = talker(9.0, f0=125, pause_p=0.0, rng=rng)
    other = talker(9.0, f0=215, tract=0.84, pause_p=0.0, rng=rng)
    assert det.findings(det.assess(prof, same, _full(same))) == []
    found = det.findings(det.assess(prof, other, _full(other), t0=50.0))
    assert len(found) == 1 and found[0].other_s >= 3.0 and found[0].start_s >= 50.0
    assert 0.55 <= found[0].confidence <= 0.97


def test_lip_sync_flags_speech_without_mouth_motion() -> None:
    rate = 10.0
    t = np.arange(300) / rate
    speech = ((t % 6) < 3).astype(float)  # 3 s nói / 3 s im
    rng = np.random.default_rng(8)
    talking_mouth = (
        0.2
        + speech * 0.15 * np.abs(np.sin(2 * np.pi * 4 * t))
        + 0.005 * rng.standard_normal(len(t))
    )
    still_mouth = 0.2 + 0.005 * rng.standard_normal(len(t))
    own = lip_sync(speech, mouth_motion(talking_mouth, rate), rate)
    other = lip_sync(speech, mouth_motion(still_mouth, rate), rate)
    assert own.valid and not own.off_camera and own.r > 0.5
    assert other.valid and other.off_camera
    assert not lip_sync(speech, np.zeros_like(t), rate).valid  # không thấy mặt ⇒ không kết luận


def test_remote_monitor_reports_second_voice() -> None:
    rng = np.random.default_rng(9)
    det = SecondVoiceDetector()
    enroll = talker(9.0, f0=120, pause_p=0.0, rng=rng)
    prof = det.enroll(enroll, _full(enroll))
    sil = np.zeros(SR, np.float32)
    exam = np.concatenate(
        [
            sil,
            talker(2.0, f0=120, pause_p=0.0, rng=rng),
            sil,
            talker(4.0, f0=220, tract=0.85, pause_p=0.0, rng=rng),
            sil,
        ]
    )
    found = RemoteAudioMonitor(EnergyVad(), det, prof).analyze(
        add_noise(exam, 30, rng, ref_power=0.01), t0=10.0
    )
    kinds = [f.kind for f in found]
    assert kinds == ["second_voice"], found
    assert found[0].start_s >= 13.5  # giọng thứ hai bắt đầu ở giây 4 của đoạn
