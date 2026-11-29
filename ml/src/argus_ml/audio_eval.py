"""Đánh giá tái lập mô-đun âm thanh (P5.4) — dữ liệu tổng hợp/mô phỏng, KHÔNG có ghi âm người thật.

1. VAD: câu đọc TTS (Windows SAPI; nền tảng khác: lời nói tổng hợp) ghép với khoảng lặng, cộng nhiễu
   hồng ở nhiều SNR. Nhãn chuẩn = "VAD tiên tri" trên tín hiệu sạch (năng lượng ≥ đỉnh − 35 dB, lấp
   khoảng ngắt < 0,3 s). Điểm theo khung 32 ms: precision/recall/F1.
2. Hướng nguồn: phòng 8×7×3 m mô phỏng bằng nguồn ảnh + đuôi vang khuếch tán (RT60 0,3/0,5/0,7 s),
   nguồn tại vị trí ghế (cao 1,2 m), mảng 4 mic gắn tường trước (cao 2,5 m), nhiễu cảm biến 20 dB.
   Sai số góc (trung vị, p90) và tỉ lệ ghế thật nằm trong chùm ±12°.
3. Giọng thứ hai: quần thể "người nói" tổng hợp (F0 90–240 Hz × hệ số thanh quản 0,82–1,15) — mỗi
   người đăng ký 12 s; thử thật (cùng người, 6 × 10 s) và giả (người khác, câu 6 s và 3 s). ROC/EER
   trên điểm z từng cửa sổ 3 s; cảnh báo sai/giờ lời nói kèm cận trên 95% (quy tắc 3 khi bằng 0).
   Kèm cặp giọng TTS Zira/David (nếu có Windows).
4. Thì thầm: phân loại thì thầm/nói thường trên tín hiệu có vang (RT60 0,4 s).

Giới hạn: giọng tổng hợp đơn giản hơn giọng người (ít biến thiên trong cùng người, không có đồng thanh,
không có tiếng Việt). Đây là kiểm chứng thuật toán; số liệu vận hành phải đo lại trên ghi âm phòng
thi có gán nhãn theo docs/data/protocol.md trước khi bật âm thanh cho kỳ thi thật.
"""

from __future__ import annotations

import json
import sys
import time
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np
from argus_audio import (
    ArrayPose,
    EnergyVad,
    HallAudioMonitor,
    MicArray,
    SecondVoiceDetector,
    Segment,
    SileroVad,
    SrpPhat,
    seats_in_beam,
    speech_segments,
)
from argus_audio.features import frame_signal, rms_dbfs
from argus_audio.io import load_mono_16k
from argus_audio.sim import add_noise, array_capture, sapi_tts, talker
from sklearn.metrics import roc_curve

ROOT = Path(__file__).resolve().parents[2].parent
SR = 16_000
HOP = 512
BLUE, ORANGE, INK, MUTED, GRID = "#2a78d6", "#eb6834", "#0b0b0b", "#898781", "#e1e0d9"
TEXTS = [
    "Please write your candidate number at the top of every answer sheet.",
    "You have ninety minutes to complete all sections of this examination.",
    "Mobile phones and smart watches must be switched off and placed in your bag.",
    "If you need assistance, raise your hand and wait for the invigilator.",
    "The quick brown fox jumps over the lazy dog near the river bank.",
    "Check your answers carefully before you hand in the paper.",
    "Today I will take the final exam in computer science and I will work alone.",
    "Number seven is the hardest question, so leave it until the end.",
]
POSE = ArrayPose(4.0, 0.3, 90.0)
SEATS = [
    (f"{chr(65 + r)}{c + 1}", 1.0 + 1.2 * c, 1.5 + 1.1 * r) for r in range(5) for c in range(6)
]


# ── Dữ liệu ──
def tts_corpus(cache: Path) -> dict[str, list[np.ndarray]] | None:
    if sys.platform != "win32":
        return None
    cache.mkdir(parents=True, exist_ok=True)
    out: dict[str, list[np.ndarray]] = {}
    for voice in ("Zira", "David"):
        clips = []
        for i, text in enumerate(TEXTS):
            p = cache / f"{voice}_{i}.wav"
            if not p.exists() and not sapi_tts(text, f"Microsoft {voice} Desktop", str(p)):
                return None
            clips.append(load_mono_16k(p))
        out[voice] = clips
    return out


def _trim(x: np.ndarray) -> np.ndarray:
    db = rms_dbfs(frame_signal(x, HOP, HOP))
    on = np.flatnonzero(db >= db.max() - 35)
    return x[on[0] * HOP : (on[-1] + 1) * HOP] if len(on) else x


def oracle_mask(clean: np.ndarray, fill_s: float = 0.3) -> np.ndarray:
    db = rms_dbfs(frame_signal(clean, HOP, HOP))
    m = db >= db.max() - 35
    gap = int(fill_s * SR / HOP)
    idx = np.flatnonzero(m)
    for a, b in pairwise(idx):
        if 1 < b - a <= gap:
            m[a:b] = True
    return m


def segments_mask(segs: list[Segment], n: int) -> np.ndarray:
    m = np.zeros(n, bool)
    for s in segs:
        m[int(s.start_s * SR / HOP) : int(np.ceil(s.end_s * SR / HOP))] = True
    return m


def _scene(clips: list[np.ndarray], rng: np.random.Generator) -> np.ndarray:
    parts = [np.zeros(int(rng.uniform(0.5, 1.5) * SR), np.float32)]
    for i in rng.permutation(len(clips))[:4]:
        parts += [_trim(clips[i]), np.zeros(int(rng.uniform(0.6, 2.0) * SR), np.float32)]
    return np.concatenate(parts)


# ── 1. VAD ──
def vad_eval(
    corpus: dict[str, list[np.ndarray]] | None, rng: np.random.Generator, models: Path
) -> list[dict[str, Any]]:
    if corpus is None:  # không có SAPI ⇒ lời nói tổng hợp
        corpus = {
            "synth": [
                talker(rng.uniform(1.5, 3.0), f0=rng.uniform(100, 220), rng=rng, pause_p=0.0)
                for _ in range(8)
            ]
        }
    scenes = [_scene(clips, rng) for clips in corpus.values() for _ in range(3)]
    vads = [EnergyVad()] + (
        [SileroVad(models / "silero_vad.onnx")] if (models / "silero_vad.onnx").exists() else []
    )
    rows = []
    for snr in (20, 10, 5, 0):
        noisy = [add_noise(s, snr, rng, ref_power=float(np.mean(_trim(s) ** 2))) for s in scenes]
        for vad in vads:
            tp = fp = fn = 0
            for clean, x in zip(scenes, noisy, strict=True):
                truth = oracle_mask(clean)
                pred = segments_mask(speech_segments(vad.probs(x), vad.hop_s), len(truth))
                tp += int((truth & pred).sum())
                fp += int((~truth & pred).sum())
                fn += int((truth & ~pred).sum())
            p, r = tp / max(1, tp + fp), tp / max(1, tp + fn)
            rows.append(
                {
                    "snr_db": snr,
                    "vad": vad.name,
                    "precision": round(p, 4),
                    "recall": round(r, 4),
                    "f1": round(2 * p * r / max(1e-9, p + r), 4),
                }
            )
    return rows


# ── 2. Hướng nguồn ──
def doa_eval(
    signals: list[np.ndarray], rng: np.random.Generator, n_pos: int = 14
) -> list[dict[str, Any]]:
    rows = []
    for rt60 in (0.3, 0.5, 0.7):
        for radius in (0.0325, 0.1):
            arr = MicArray.circular(4, radius)
            est = {w: SrpPhat(arr, SR, sector=(-90, 90), weighting=w) for w in ("onset", "uniform")}
            errs: dict[str, list[float]] = {"onset": [], "uniform": []}
            in_beam, beam_sizes = [], []
            for k in range(n_pos):
                seat = SEATS[rng.integers(len(SEATS))]
                sig = signals[k % len(signals)]
                cap = array_capture(
                    sig,
                    (seat[1], seat[2], 1.2),
                    arr,
                    center_xyz=(POSE.x_m, POSE.y_m, 2.5),
                    heading_deg=POSE.heading_deg,
                    rt60=rt60,
                    rng=rng,
                )
                cap = add_noise(cap, 20, rng, ref_power=float(np.mean(cap**2)))
                true_az = (
                    np.degrees(np.arctan2(seat[2] - POSE.y_m, seat[1] - POSE.x_m))
                    - POSE.heading_deg
                ) % 360
                for w, srp in est.items():
                    d = srp.estimate(cap)
                    errs[w].append(abs((d.azimuth_deg - true_az + 180) % 360 - 180) if d else 180.0)
                    if w == "onset" and d is not None:
                        beam = seats_in_beam(POSE, d.azimuth_deg, SEATS, 12.0)
                        in_beam.append(seat[0] in [s for s, _ in beam])
                        beam_sizes.append(len(beam))
            for w, e in errs.items():
                rows.append(
                    {
                        "rt60_s": rt60,
                        "array_diameter_cm": round(200 * radius, 1),
                        "weighting": w,
                        "median_err_deg": round(float(np.median(e)), 2),
                        "p90_err_deg": round(float(np.percentile(e, 90)), 2),
                        "seat_in_beam": round(float(np.mean(in_beam)), 3) if w == "onset" else None,
                        "median_beam_seats": float(np.median(beam_sizes)) if w == "onset" else None,
                        "n": len(e),
                    }
                )
    return rows


# ── 3. Giọng thứ hai ──
def _full(x: np.ndarray) -> list[Segment]:
    return [Segment(0.0, len(x) / SR, 1.0)]


def speaker_eval(rng: np.random.Generator, n_speakers: int = 24) -> dict[str, Any]:
    spk = [(float(rng.uniform(90, 240)), float(rng.uniform(0.82, 1.15))) for _ in range(n_speakers)]
    det = SecondVoiceDetector()
    genuine_z, impostor_z = [], []
    fa_episodes, genuine_s = 0, 0.0
    hits: dict[float, list[bool]] = {6.0: [], 3.0: []}
    for i, (f0, tract) in enumerate(spk):
        enroll = talker(12.0, f0=f0, tract=tract, pause_p=0.0, rng=rng)
        prof = det.enroll(enroll, _full(enroll))
        for _ in range(6):
            g = talker(10.0, f0=f0, tract=tract, pause_p=0.0, rng=rng)
            ws = det.assess(prof, g, _full(g))
            genuine_z += [w.z for w in ws]
            fa_episodes += len(det.findings(ws))
            genuine_s += len(g) / SR
        for j in rng.choice([k for k in range(n_speakers) if k != i], 4, replace=False):
            f2, t2 = spk[j]
            for dur, sink in hits.items():
                im = talker(dur, f0=f2, tract=t2, pause_p=0.0, rng=rng)
                ws = det.assess(prof, im, _full(im))
                impostor_z += [w.z for w in ws]
                sink.append(bool(det.findings(ws)))
    y = np.r_[np.zeros(len(genuine_z)), np.ones(len(impostor_z))]
    s = -np.r_[genuine_z, impostor_z]
    fpr, tpr, _ = roc_curve(y, s)
    k = int(np.nanargmin(np.abs(fpr - (1 - tpr))))
    hours = genuine_s / 3600
    return {
        "speakers": n_speakers,
        "genuine_windows": len(genuine_z),
        "impostor_windows": len(impostor_z),
        "window_eer": round(float((fpr[k] + 1 - tpr[k]) / 2), 4),
        "window_fpr_at_threshold": round(float(np.mean(np.array(genuine_z) < -det.z_threshold)), 4),
        "window_tpr_at_threshold": round(
            float(np.mean(np.array(impostor_z) < -det.z_threshold)), 4
        ),
        "z_threshold": det.z_threshold,
        "strong_z": det.strong_z,
        "min_other_s": det.min_other_s,
        "detect_6s": round(float(np.mean(hits[6.0])), 4),
        "detect_3s": round(float(np.mean(hits[3.0])), 4),
        "false_alarms": fa_episodes,
        "false_alarms_per_speech_hour": round(fa_episodes / hours, 3),
        # Quy tắc 3: không quan sát thấy sự kiện nào trong T giờ ⇒ cận trên 95% ≈ 3/T
        "fa_per_hour_upper95": round(
            (3.0 if fa_episodes == 0 else fa_episodes + 2 * np.sqrt(fa_episodes)) / hours, 3
        ),
        "genuine_speech_s": round(genuine_s, 1),
        "genuine_z": [round(z, 3) for z in genuine_z],
        "impostor_z": [round(z, 3) for z in impostor_z],
    }


def tts_speaker_check(
    corpus: dict[str, list[np.ndarray]] | None, models: Path
) -> dict[str, Any] | None:
    if corpus is None or not (models / "silero_vad.onnx").exists():
        return None
    vad, det = SileroVad(models / "silero_vad.onnx"), SecondVoiceDetector()

    def segs(x: np.ndarray) -> list[Segment]:
        return speech_segments(vad.probs(x), vad.hop_s)

    enroll = np.concatenate([_trim(c) for c in corpus["Zira"][:4]])  # ≈ 14 s lời nói
    prof = det.enroll(enroll, segs(enroll))
    out: dict[str, Any] = {}
    for voice in ("Zira", "David"):
        zs, flagged = [], 0
        for c in corpus[voice][4:]:
            ws = det.assess(prof, c, segs(c))
            zs += [w.z for w in ws]
            flagged += int(bool(det.findings(ws)))
        out[voice] = {
            "windows": len(zs),
            "z_min": round(min(zs), 2),
            "z_max": round(max(zs), 2),
            "flagged_utterances": flagged,
            "utterances": len(corpus[voice][4:]),
        }
    return out


# ── 4. Thì thầm ──
def whisper_eval(rng: np.random.Generator, n: int = 12) -> dict[str, Any]:
    arr = MicArray.circular(4, 0.1)
    mon = HallAudioMonitor(arr, POSE, SEATS, sector=(-90, 90))
    conf = {
        "whisper": {"whisper": 0, "talking": 0, "none": 0},
        "talking": {"whisper": 0, "talking": 0, "none": 0},
    }
    for k in range(2 * n):
        voiced = k % 2 == 0
        seat = SEATS[rng.integers(len(SEATS))]
        sig = talker(2.0, voiced=voiced, rng=rng) * (1.0 if voiced else 0.25)
        sig = np.concatenate([np.zeros(SR, np.float32), sig, np.zeros(SR, np.float32)])
        cap = array_capture(
            sig,
            (seat[1], seat[2], 1.2),
            arr,
            center_xyz=(POSE.x_m, POSE.y_m, 2.5),
            heading_deg=POSE.heading_deg,
            rt60=0.4,
            rng=rng,
        )
        cap = add_noise(cap, 25, rng, ref_power=float(np.mean(cap**2)))
        found = mon.analyze(cap)
        conf["talking" if voiced else "whisper"][found[0].kind if found else "none"] += 1
    return conf


# ── Biểu đồ ──
def _plt():  # type: ignore[no-untyped-def]
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 9,
            "axes.edgecolor": MUTED,
            "axes.labelcolor": INK,
            "xtick.color": MUTED,
            "ytick.color": MUTED,
        }
    )
    return plt


def _clean(ax) -> None:  # type: ignore[no-untyped-def]
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)


def chart_vad(rows: list[dict[str, Any]], path: Path) -> None:
    plt = _plt()
    fig, ax = plt.subplots(figsize=(6, 3.2), dpi=150)
    names = {"silero-vad-v5": ("Silero VAD v5", BLUE), "energy-vad": ("VAD năng lượng", ORANGE)}
    for vad, (label, color) in names.items():
        pts = sorted((r["snr_db"], r["f1"]) for r in rows if r["vad"] == vad)
        if not pts:
            continue
        xs, ys = zip(*pts, strict=True)
        ax.plot(xs, ys, color=color, lw=2, marker="o", ms=5, mec="white", mew=1.5, label=label)
        ax.text(xs[0] + 0.6, ys[0], f"{ys[0]:.2f}", color=INK, va="center", fontsize=8)
        ax.text(
            xs[-1] - 0.6, ys[-1], f"{ys[-1]:.2f}", color=INK, va="center", ha="right", fontsize=8
        )
    ax.set_xlabel("SNR (dB, nhiễu hồng)")
    ax.set_ylabel("F1 theo khung 32 ms")
    ax.set_ylim(0, 1.05)
    ax.invert_xaxis()
    ax.grid(axis="y", color=GRID, lw=0.6)
    ax.legend(frameon=False, loc="lower left")
    _clean(ax)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def chart_doa(rows: list[dict[str, Any]], path: Path) -> None:
    plt = _plt()
    sel = [r for r in rows if r["weighting"] == "onset"]
    fig, ax = plt.subplots(figsize=(6, 0.42 * len(sel) + 1.0), dpi=150)
    for i, r in enumerate(sel):
        ax.plot([r["median_err_deg"], r["p90_err_deg"]], [i, i], color=BLUE, lw=1.5, zorder=2)
        ax.scatter(
            [r["median_err_deg"]], [i], s=36, color=BLUE, edgecolor="white", linewidth=1.5, zorder=3
        )
        ax.scatter(
            [r["p90_err_deg"]],
            [i],
            s=36,
            facecolor="white",
            edgecolor=BLUE,
            linewidth=1.5,
            zorder=3,
        )
        ax.text(
            r["p90_err_deg"] + 0.8,
            i,
            f"{r['median_err_deg']:.1f}° / {r['p90_err_deg']:.1f}°",
            va="center",
            color=INK,
            fontsize=8,
        )
    ax.set_yticks(
        range(len(sel)),
        [f"RT60 {r['rt60_s']:.1f} s, mảng Ø{r['array_diameter_cm']:g} cm" for r in sel],
    )
    ax.axvline(12, color=MUTED, lw=0.8, ls="--")
    ax.text(12.3, len(sel) - 0.45, "chùm ±12°", color=MUTED, fontsize=8)
    ax.set_xlabel("Sai số hướng (độ) — chấm đặc: trung vị, chấm rỗng: p90")
    ax.grid(axis="x", color=GRID, lw=0.6)
    _clean(ax)
    ax.spines["left"].set_visible(False)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def chart_speaker(res: dict[str, Any], path: Path) -> None:
    z_thr = res["z_threshold"]
    plt = _plt()
    fig, ax = plt.subplots(figsize=(6, 3.0), dpi=150)
    g, im = np.array(res["genuine_z"]), np.array(res["impostor_z"])
    lo = max(-60.0, float(min(g.min(), im.min())))
    bins = np.linspace(lo, max(4.0, float(g.max())), 50)
    ax.hist(np.clip(g, lo, None), bins=bins, color=BLUE, alpha=0.85, label="Cùng người (đăng ký)")
    ax.hist(np.clip(im, lo, None), bins=bins, color=ORANGE, alpha=0.75, label="Người khác")
    ax.axvline(-z_thr, color=INK, lw=1, ls="--")
    ax.text(-z_thr + 0.5, ax.get_ylim()[1] * 0.92, f"ngưỡng z = −{z_thr:g}", color=INK, fontsize=8)
    ax.set_xlabel("Điểm z của cửa sổ 3 s so với hồ sơ giọng (cắt ở −60)")
    ax.set_ylabel("Số cửa sổ")
    ax.grid(axis="y", color=GRID, lw=0.6)
    ax.legend(frameon=False, loc="upper left")
    _clean(ax)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


# ── Báo cáo ──
def write_md(res: dict[str, Any], path: Path) -> None:
    vad_rows = "\n".join(
        f"| {r['snr_db']} | {'Silero VAD v5' if r['vad'].startswith('silero') else 'Năng lượng'} | {r['precision']:.3f} | {r['recall']:.3f} | **{r['f1']:.3f}** |"
        for r in sorted(res["vad"], key=lambda r: (-r["snr_db"], r["vad"]))
    )
    doa_rows = "\n".join(
        f"| {r['rt60_s']:.1f} | {r['array_diameter_cm']:g} | {'khởi âm' if r['weighting'] == 'onset' else 'đều'} | {r['median_err_deg']:.1f} | {r['p90_err_deg']:.1f} | "
        f"{'' if r['seat_in_beam'] is None else f'{100 * r["seat_in_beam"]:.0f}% (chùm ~{r["median_beam_seats"]:g} ghế)'} |"
        for r in res["doa"]
    )
    sp = res["speaker"]
    onset = [r for r in res["doa"] if r["weighting"] == "onset"]
    beam_lo = min(r["median_beam_seats"] for r in onset)
    beam_hi = max(r["median_beam_seats"] for r in onset)
    best = min(onset, key=lambda r: r["median_err_deg"])
    worst = max(onset, key=lambda r: r["p90_err_deg"])
    tts = res.get("tts_speaker")
    tts_md = (
        "\n".join(
            f"| {v} | {d['utterances']} câu / {d['windows']} cửa sổ | {d['z_min']} … {d['z_max']} | {d['flagged_utterances']}/{d['utterances']} |"
            for v, d in tts.items()
        )
        if tts
        else "| (không có Windows SAPI) | | | |"
    )
    wh = res["whisper"]
    text = f"""# Đánh giá mô-đun âm thanh (P5.4)

> Sinh tự động bởi `argus-ml bench audio` lúc {res["generated_at"]} — mọi số liệu dưới đây đến từ lần chạy
> này (seed {res["seed"]}), không gõ tay. Thời gian chạy {res["elapsed_s"]:.0f} s.

**Phạm vi và giới hạn.** Dữ liệu hoàn toàn tổng hợp/mô phỏng: câu đọc TTS của Windows (2 giọng tiếng Anh),
lời nói tổng hợp nguồn–bộ lọc, phòng mô phỏng bằng phương pháp nguồn ảnh. Đây là bằng chứng thuật toán
đúng và có biên an toàn, **chưa phải** số đo vận hành: trước khi bật âm thanh trong kỳ thi thật phải đo
lại trên ghi âm phòng thi có gán nhãn (docs/data/protocol.md), đặc biệt với tiếng Việt và giọng thật.

## 1. Phát hiện tiếng nói (VAD)

Câu đọc TTS ghép khoảng lặng 0,6–2 s, nhiễu hồng; nhãn chuẩn = năng lượng tín hiệu sạch ≥ đỉnh − 35 dB
(lấp ngắt < 0,3 s). Chấm theo khung 32 ms sau phân đoạn có trễ (đoạn ≥ 0,25 s, gộp lặng < 0,3 s).

| SNR (dB) | VAD | Precision | Recall | F1 |
|---:|---|---:|---:|---:|
{vad_rows}

![F1 của VAD theo SNR](img/audio_vad_f1.png)

**Đọc kết quả.** VAD năng lượng tốt ở phòng yên tĩnh (SNR cao) nhưng sụp khi nhiễu lớn vì chỉ so mức âm
với nền; Silero giữ F1 cao hơn ở SNR thấp nhờ học đặc trưng phổ–thời gian của lời nói. Vì vậy: thi từ xa
(phòng ồn không kiểm soát) dùng Silero; phòng thi tập trung yên tĩnh dùng VAD năng lượng cho mảng mic
vì nó nhạy với thì thầm (Silero học chủ yếu trên giọng hữu thanh).

## 2. Hướng nguồn âm (SRP-PHAT) và gán ghế

Phòng 8×7×3 m, mảng 4 mic tròn gắn tường trước (cao 2,5 m), nguồn ở vị trí ghế ngẫu nhiên (cao 1,2 m),
lưới 30 ghế 1,2 × 1,1 m, nhiễu cảm biến 20 dB; mỗi cấu hình {res["doa"][0]["n"]} vị trí.

| RT60 (s) | Đường kính mảng (cm) | Trọng số khung | Sai số trung vị (°) | p90 (°) | Ghế thật nằm trong chùm ±12° |
|---:|---:|---|---:|---:|---|
{doa_rows}

![Sai số hướng theo độ vang và kích thước mảng](img/audio_doa_error.png)

**Đọc kết quả.** Trọng số "khởi âm" (âm trực tiếp đến trước phản xạ — precedence effect) cho sai số
thấp hơn cộng đều các khung ở các cấu hình đo. Tốt nhất: RT60 {best["rt60_s"]:.1f} s, mảng Ø{best["array_diameter_cm"]:g} cm —
trung vị {best["median_err_deg"]:.1f}°; khó nhất: RT60 {worst["rt60_s"]:.1f} s, mảng Ø{worst["array_diameter_cm"]:g} cm — p90 {worst["p90_err_deg"]:.1f}°.
Nhưng một mảng chỉ cho **hướng**, không cho khoảng cách: chùm ±12° kéo dài từ bàn đầu đến cuối phòng nên
chứa trung vị {beam_lo:g}–{beam_hi:g} ghế ⇒ âm thanh từ một mảng chỉ khoanh **vùng** để giám thị quan sát. Edge
chỉ gắn ghế khi chùm ≤ 2 ghế (hiếm với một mảng), còn lại phát sự kiện cấp phòng kèm danh sách ghế trong
chùm; muốn chỉ đúng ghế cần ≥ 2 mảng đặt ở hai tường (giao tia — `triangulate`) hoặc kết hợp camera.

## 3. Giọng nói thứ hai (thi từ xa — V15)

Hồ sơ giọng = Gaussian MFCC c1..c19 + phân bố log-F0, hiệu chuẩn theo từng thí sinh (leave-one-out trên
cửa sổ 3 s chồng lấn 50%). Quyết định: một đợt có ≥ {sp["min_other_s"]:g} s cửa sổ z < −{sp["z_threshold"]:g}, hoặc một cửa sổ có
z < −{sp["strong_z"]:g} (bằng chứng rất mạnh — bắt được câu ngắn). Quần thể {sp["speakers"]} người nói tổng hợp;
{sp["genuine_windows"]} cửa sổ thật, {sp["impostor_windows"]} cửa sổ giả.

| Chỉ số | Giá trị |
|---|---:|
| EER theo cửa sổ 3 s | {sp["window_eer"]:.3f} |
| Tỉ lệ cửa sổ thật có z < −{sp["z_threshold"]:g} | {sp["window_fpr_at_threshold"]:.3f} |
| Tỉ lệ cửa sổ giả có z < −{sp["z_threshold"]:g} | {sp["window_tpr_at_threshold"]:.3f} |
| Câu 6 s của người khác gây cảnh báo | {sp["detect_6s"]:.3f} |
| Câu 3 s của người khác gây cảnh báo | {sp["detect_3s"]:.3f} |
| Cảnh báo sai trên {sp["genuine_speech_s"] / 3600:.2f} giờ lời nói của chính thí sinh | {sp["false_alarms"]} (≈ {sp["false_alarms_per_speech_hour"]:.1f}/giờ; cận trên 95%: {sp["fa_per_hour_upper95"]:.1f}/giờ) |

![Phân bố điểm z: cùng người và người khác](img/audio_speaker_z.png)

Cặp giọng TTS (đăng ký bằng 4 câu giọng Zira, thử 4 câu khác của mỗi giọng):

| Giọng thử | Số lượng | Khoảng z | Câu bị cảnh báo |
|---|---|---|---:|
{tts_md}

**Đọc kết quả.** Khác giới/khác cao độ rõ (F0) tách gần như tuyệt đối; khó nhất là hai người cùng giới,
giọng gần nhau — đó là phần đuôi chồng lấn của biểu đồ. Cửa sổ 3 s (thay vì 1,5 s), sàn phương sai log-F0
và chặn trên KL từng thành phần làm co đuôi điểm "cùng người"; quy tắc đợt (≥ 2 cửa sổ) giữ cảnh báo sai
thấp. Lưu ý thống kê: số giờ lời nói thử còn ít nên cận trên cảnh báo sai còn rộng — cần dữ liệu thật. Đồng bộ môi (`lip_sync`) bổ sung chứng cứ độc lập
với nhận dạng giọng: có tiếng nói mà môi trên webcam không động ⇒ người ngoài khung hình.

## 4. Thì thầm và nói thường (phòng vang RT60 0,4 s)

| Thực tế \\ Dự đoán | Thì thầm | Nói thường | Không phát hiện |
|---|---:|---:|---:|
| Thì thầm | {wh["whisper"]["whisper"]} | {wh["whisper"]["talking"]} | {wh["whisper"]["none"]} |
| Nói thường | {wh["talking"]["whisper"]} | {wh["talking"]["talking"]} | {wh["talking"]["none"]} |

Cả hai lớp đều ánh xạ sang V09 (trao đổi, thì thầm); phân loại chỉ dùng làm đặc trưng giải thích và cộng
độ tin cậy. Thì thầm thật có phổ đa dạng hơn mô phỏng ⇒ ngưỡng phải hiệu chỉnh lại trên dữ liệu thật.

## Tái lập

```powershell
uv sync --project ml
ml/.venv/Scripts/argus-ml bench audio --out ml/runs/audio
```
"""
    path.write_text(text, "utf-8")


def run(out_dir: Path, seed: int = 7, models: Path | None = None) -> dict[str, Any]:
    t0 = time.perf_counter()
    rng = np.random.default_rng(seed)
    models = models or ROOT / "models"
    out_dir.mkdir(parents=True, exist_ok=True)
    corpus = tts_corpus(out_dir / "tts")
    signals = (
        [_trim(c) for c in corpus["David"][:4]] + [_trim(c) for c in corpus["Zira"][:4]]
        if corpus
        else [talker(2.5, f0=float(f), rng=rng) for f in (110, 150, 200, 230)]
    )
    res: dict[str, Any] = {
        "seed": seed,
        "generated_at": time.strftime("%Y-%m-%d %H:%M"),
        "tts": corpus is not None,
        "vad": vad_eval(corpus, rng, models),
        "doa": doa_eval(signals, rng),
        "speaker": speaker_eval(rng),
        "tts_speaker": tts_speaker_check(corpus, models),
        "whisper": whisper_eval(rng),
    }
    res["elapsed_s"] = round(time.perf_counter() - t0, 1)
    img = ROOT / "docs" / "evaluation" / "img"
    img.mkdir(parents=True, exist_ok=True)
    chart_vad(res["vad"], img / "audio_vad_f1.png")
    chart_doa(res["doa"], img / "audio_doa_error.png")
    chart_speaker(res["speaker"], img / "audio_speaker_z.png")
    write_md(res, ROOT / "docs" / "evaluation" / "audio.md")
    (out_dir / "audio_eval.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), "utf-8")
    return res
