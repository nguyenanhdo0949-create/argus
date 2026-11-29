"""Mô phỏng âm học cho kiểm thử/đánh giá tái lập — không cần ghi âm người thật.

- `vowel`/`talker`: nguồn–bộ lọc (chuỗi xung thanh môn có F0 hoặc nhiễu trắng khi thì thầm) qua các
  bộ cộng hưởng formant; "người nói" khác nhau ⇔ F0 nền + hệ số chiều dài thanh quản khác nhau.
- `shoebox_rir`: đáp ứng xung phòng hộp chữ nhật bằng phương pháp nguồn ảnh (Allen & Berkley 1979)
  đến bậc `max_order`, cộng đuôi vang khuếch tán suy giảm mũ theo RT60 (Sabine) gồm nhiều sóng phẳng
  từ hướng ngẫu nhiên ⇒ đúng tương quan không gian giữa các mic gần nhau.
- `array_capture`: tín hiệu thu được tại từng mic của một mảng đặt trong phòng.
"""

from __future__ import annotations

from itertools import product

import numpy as np
from scipy.signal import fftconvolve, lfilter

from argus_audio.doa import SPEED_OF_SOUND, MicArray

VOWELS = {  # formant (Hz) giọng nam trưởng thành; giọng khác nhân với hệ số thanh quản
    "a": (730, 1090, 2440),
    "e": (530, 1840, 2480),
    "i": (270, 2290, 3010),
    "o": (570, 840, 2410),
    "u": (300, 870, 2240),
}


def _resonate(
    x: np.ndarray, sr: int, freqs: tuple[float, ...], bws: tuple[float, ...]
) -> np.ndarray:
    y = x
    for f, bw in zip(freqs, bws, strict=True):
        if f >= sr / 2:
            continue
        r = np.exp(-np.pi * bw / sr)
        a = [1.0, -2 * r * np.cos(2 * np.pi * f / sr), r * r]
        y = lfilter([1 - r], a, y)
    return y


def vowel(
    vowel_name: str,
    dur_s: float,
    *,
    sr: int = 16_000,
    f0: float = 120.0,
    tract: float = 1.0,
    voiced: bool = True,
    rng: np.random.Generator | None = None,
) -> np.ndarray:
    rng = rng or np.random.default_rng(0)
    n = int(dur_s * sr)
    if voiced:
        src = np.zeros(n)
        t = 0.0
        while t < n:
            src[int(t)] = 1.0
            t += sr / (f0 * (1 + 0.01 * rng.standard_normal()))  # jitter 1%
        src = lfilter([1.0], [1.0, -0.97], src)  # độ dốc phổ thanh môn ≈ −6 dB/oct
    else:
        src = rng.standard_normal(n) * 0.3
    formants = tuple(f * tract for f in VOWELS[vowel_name])
    # Thì thầm: thanh môn mở ⇒ formant rộng băng hơn và F1 cao hơn (Jovičić 1998)
    bws = (80.0, 100.0, 140.0) if voiced else (250.0, 300.0, 350.0)
    if not voiced:
        formants = (formants[0] * 1.15, *formants[1:])
    y = _resonate(src, sr, formants, bws)
    env = np.sin(np.pi * np.linspace(0, 1, n)) ** 0.6  # đường bao âm tiết
    y = y * env
    out: np.ndarray = (y / (np.max(np.abs(y)) + 1e-12) * 0.5).astype(np.float32)
    return out


def talker(
    dur_s: float,
    *,
    sr: int = 16_000,
    f0: float = 120.0,
    tract: float = 1.0,
    voiced: bool = True,
    syllable_s: tuple[float, float] = (0.12, 0.3),
    pause_p: float = 0.15,
    rng: np.random.Generator | None = None,
) -> np.ndarray:
    """Chuỗi "âm tiết" nguyên âm ngẫu nhiên với ngữ điệu nhẹ — tín hiệu giống lời nói của một người."""
    rng = rng or np.random.default_rng(0)
    out: list[np.ndarray] = []
    total = 0
    names = list(VOWELS)
    while total < dur_s * sr:
        if rng.random() < pause_p:
            seg = np.zeros(int(rng.uniform(0.08, 0.25) * sr), np.float32)
        else:
            f = f0 * (1 + 0.08 * rng.standard_normal())
            seg = vowel(
                names[rng.integers(len(names))],
                rng.uniform(*syllable_s),
                sr=sr,
                f0=f,
                tract=tract,
                voiced=voiced,
                rng=rng,
            )
        out.append(seg)
        total += len(seg)
    return np.concatenate(out)[: int(dur_s * sr)]


def fractional_delay(x: np.ndarray, delay_samples: float) -> np.ndarray:
    """Trễ phân số bằng dịch pha trong miền tần số (tín hiệu được đệm để tránh quấn vòng)."""
    n = len(x)
    pad = int(np.ceil(abs(delay_samples))) + 64
    m = n + 2 * pad
    f = np.fft.rfftfreq(m)
    y = np.fft.irfft(
        np.fft.rfft(np.pad(x, (pad, pad))) * np.exp(-2j * np.pi * f * delay_samples), m
    )
    return y[pad : pad + n].astype(np.float32)


def pink_noise(n: int, rng: np.random.Generator) -> np.ndarray:
    f = np.fft.rfftfreq(n)
    spec = (rng.standard_normal(len(f)) + 1j * rng.standard_normal(len(f))) / np.sqrt(
        np.maximum(f, 1.0 / n)
    )
    x = np.fft.irfft(spec, n)
    return (x / (np.std(x) + 1e-12)).astype(np.float32)


def add_noise(
    x: np.ndarray,
    snr_db: float,
    rng: np.random.Generator,
    color: str = "pink",
    ref_power: float | None = None,
) -> np.ndarray:
    """Cộng nhiễu cảm biến ĐỘC LẬP cho từng kênh (nhiễu không gian của phòng: dùng `diffuse_noise`)."""
    x = np.asarray(x, np.float32)
    shape = x.shape if x.ndim > 1 else (1, x.shape[-1])

    def gen(n: int) -> np.ndarray:
        if color == "pink":
            return pink_noise(n, rng)
        return rng.standard_normal(n, dtype=np.float32)

    noise = np.stack([gen(shape[-1]) for _ in range(shape[0])]).reshape(x.shape)
    p_sig = ref_power if ref_power is not None else float(np.mean(x**2))
    out: np.ndarray = (x + noise * np.sqrt(p_sig / 10 ** (snr_db / 10))).astype(np.float32)
    return out


def _sinc_kernel(frac: float, half: int = 16) -> np.ndarray:
    k = np.arange(-half, half + 1) - frac
    out: np.ndarray = np.sinc(k) * np.hanning(2 * half + 1)
    return out


def shoebox_rir(
    src: tuple[float, float, float],
    mic: tuple[float, float, float],
    *,
    room: tuple[float, float, float] = (8.0, 7.0, 3.0),
    fs: int = 16_000,
    rt60: float = 0.4,
    max_order: int = 3,
) -> np.ndarray:
    """Phần sớm (nguồn ảnh) của đáp ứng xung giữa 1 nguồn và 1 mic; biên độ đường thẳng = 1/(4πd)."""
    lx, ly, lz = room
    vol, area = lx * ly * lz, 2 * (lx * ly + lx * lz + ly * lz)
    alpha = min(0.99, 0.161 * vol / (area * rt60))
    beta = np.sqrt(1 - alpha)
    length = int((rt60 + 0.05) * fs)
    h = np.zeros(length + 64)
    rng_n = range(-max_order, max_order + 1)
    for px, py, pz in product((0, 1), repeat=3):
        for nx, ny, nz in product(rng_n, repeat=3):
            order = abs(nx - px) + abs(nx) + abs(ny - py) + abs(ny) + abs(nz - pz) + abs(nz)
            if order > max_order:
                continue
            img = np.array(
                [
                    (1 - 2 * px) * src[0] + 2 * nx * lx,
                    (1 - 2 * py) * src[1] + 2 * ny * ly,
                    (1 - 2 * pz) * src[2] + 2 * nz * lz,
                ]
            )
            d = float(np.linalg.norm(img - np.asarray(mic)))
            t = d / SPEED_OF_SOUND * fs
            i0 = int(np.floor(t))
            if i0 + 17 >= len(h) or i0 - 16 < 0:
                continue
            h[i0 - 16 : i0 + 17] += beta**order / (4 * np.pi * d) * _sinc_kernel(t - i0)
    return h[:length]


def array_capture(
    signal: np.ndarray,
    src_xyz: tuple[float, float, float],
    array: MicArray,
    *,
    center_xyz: tuple[float, float, float],
    heading_deg: float = 0.0,
    room: tuple[float, float, float] = (8.0, 7.0, 3.0),
    fs: int = 16_000,
    rt60: float = 0.4,
    max_order: int = 3,
    late_reverb: bool = True,
    n_dirs: int = 48,
    rng: np.random.Generator | None = None,
) -> np.ndarray:
    """(M, N) — tín hiệu thu tại các mic: phần sớm (ISM) + đuôi vang khuếch tán (nếu late_reverb)."""
    rng = rng or np.random.default_rng(0)
    th = np.deg2rad(heading_deg)
    rot = np.array([[np.cos(th), -np.sin(th)], [np.sin(th), np.cos(th)]])
    mics = [(*(np.asarray(center_xyz[:2]) + rot @ p), center_xyz[2]) for p in array.positions]
    early = [
        fftconvolve(
            signal, shoebox_rir(src_xyz, m, room=room, fs=fs, rt60=rt60, max_order=max_order)
        )[: len(signal)]
        for m in mics
    ]
    out = np.array(early)
    if late_reverb:
        d = float(np.linalg.norm(np.asarray(src_xyz) - np.asarray(center_xyz)))
        vol = room[0] * room[1] * room[2]
        r_c = 0.057 * np.sqrt(vol / rt60)  # khoảng cách tới hạn
        e_direct = 1.0 / (4 * np.pi * d) ** 2
        h0 = shoebox_rir(src_xyz, mics[0], room=room, fs=fs, rt60=rt60, max_order=max_order)
        e_target = e_direct * (d / r_c) ** 2  # năng lượng vang khuếch tán theo Sabine
        e_late = max(0.0, e_target - (float(np.sum(h0**2)) - e_direct))
        if e_late > 0:
            n_tail = int(rt60 * fs)
            t = np.arange(n_tail) / fs
            env = np.exp(-3 * np.log(10) * t / rt60)
            start = int((d / SPEED_OF_SOUND + 0.02) * fs)
            tail = np.zeros((array.m, len(signal)))
            for _ in range(n_dirs):  # sóng phẳng từ hướng ngẫu nhiên ⇒ tương quan không gian đúng
                az = rng.uniform(0, 2 * np.pi)
                u = np.array([np.cos(az), np.sin(az)])
                h = rng.standard_normal(n_tail) * env
                h *= np.sqrt(e_late / n_dirs / (np.sum(h**2) + 1e-12))
                base = fftconvolve(signal, np.concatenate([np.zeros(start), h]))[: len(signal)]
                for k, p in enumerate(array.positions):
                    tail[k] += fractional_delay(base, -float((rot @ p) @ u) / SPEED_OF_SOUND * fs)
            out = out + tail
    return out.astype(np.float32)


def diffuse_noise(
    m: int, n: int, array: MicArray, fs: int, rng: np.random.Generator, n_dirs: int = 32
) -> np.ndarray:
    """Nhiễu nền khuếch tán (hồng) — các mic gần nhau tương quan mạnh ở tần số thấp như thực tế."""
    out = np.zeros((m, n), np.float32)
    for _ in range(n_dirs):
        az = rng.uniform(0, 2 * np.pi)
        u = np.array([np.cos(az), np.sin(az)])
        base = pink_noise(n, rng)
        for k, p in enumerate(array.positions):
            out[k] += fractional_delay(base, -float(p @ u) / SPEED_OF_SOUND * fs)
    scaled: np.ndarray = out / np.sqrt(n_dirs)
    return scaled


def sapi_tts(text: str, voice: str, path: str, sr: int = 16_000) -> bool:
    """Tạo giọng đọc tổng hợp bằng Windows SAPI (chỉ Windows) — dữ liệu thử không chứa giọng người thật."""
    import shutil
    import subprocess
    import sys

    exe = shutil.which("powershell")
    if sys.platform != "win32" or exe is None:
        return False
    safe = text.replace("'", "''")
    ps = (
        "Add-Type -AssemblyName System.Speech;"
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
        f"$s.SelectVoice('{voice}');"
        f"$f = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo({sr}, "
        "[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono);"
        f"$s.SetOutputToWaveFile('{path}', $f); $s.Speak('{safe}'); $s.Dispose()"
    )
    # Lệnh cố định do mã này dựng; văn bản/giọng chỉ đến từ kiểm thử, dấu nháy đơn đã được nhân đôi
    r = subprocess.run(  # noqa: S603
        [exe, "-NoProfile", "-NonInteractive", "-Command", ps],
        capture_output=True,
        timeout=120,
        check=False,
    )
    return r.returncode == 0
