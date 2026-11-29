"""Ghép video demo ARGUS từ khung hình CDP do apps/web/e2e/demo/record.demo.ts ghi (dist/demo/timeline.json).

    pnpm --dir apps/web exec playwright test -c playwright.demo.config.ts
    apps/edge-agent/.venv/Scripts/python scripts/make_demo_video.py      # cần imageio-ffmpeg + Pillow (môi trường Edge)

Kết quả: dist/demo/argus-demo.mp4 (1920×1080, 30 khung/giây, H.264, phụ đề tiếng Việt in sẵn) + ảnh bìa.
Khung hình được giữ nguyên giữa hai lần trang thay đổi (screencast chỉ phát khung khi có thay đổi) ⇒ nhịp video đúng
thời gian thật của thao tác. Toàn bộ là dữ liệu trình diễn tổng hợp — nhãn "Dữ liệu mô phỏng" ở mọi cảnh.
"""

from __future__ import annotations

import bisect
import json
from functools import lru_cache
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "dist" / "demo"
FONT_R = ROOT / "apps" / "landing" / "fonts" / "BeVietnamPro-Regular.ttf"
FONT_B = ROOT / "apps" / "landing" / "fonts" / "BeVietnamPro-Bold.ttf"
W, H, FPS = 1920, 1080, 30
INK = (12, 18, 34)
PAPER = (230, 234, 242)
MUTED = (141, 153, 179)
SEAL = (242, 99, 107)
VIOLET = (139, 124, 246)
TAG = "Dữ liệu mô phỏng — không có người thật"


@lru_cache(maxsize=16)
def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_B if bold else FONT_R), size)


def wrap(
    draw: ImageDraw.ImageDraw, text: str, fnt: ImageFont.FreeTypeFont, width: int
) -> list[str]:
    lines: list[str] = []
    cur = ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if draw.textlength(trial, font=fnt) <= width:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def seal(draw: ImageDraw.ImageDraw, cx: int, cy: int, r: int, word: str) -> None:
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=SEAL, width=8)
    draw.ellipse((cx - r + 18, cy - r + 18, cx + r - 18, cy + r - 18), outline=SEAL, width=3)
    f = font(int(r * 0.34), True)
    draw.text((cx, cy), word, font=f, fill=SEAL, anchor="mm")


def card(title: str, lines: list[str], stamp: str) -> Image.Image:
    img = Image.new("RGB", (W, H), INK)
    d = ImageDraw.Draw(img)
    for gx in range(0, W, 48):  # lưới mờ như nền Console
        d.line((gx, 0, gx, H), fill=(18, 26, 46))
    for gy in range(0, H, 48):
        d.line((0, gy, W, gy), fill=(18, 26, 46))
    x = 180
    d.text((x, 360), title, font=font(120, True), fill=PAPER)
    y = 520
    for i, line in enumerate(lines):
        d.text((x, y), line, font=font(46 if i == 0 else 34), fill=PAPER if i == 0 else MUTED)
        y += 70 if i == 0 else 54
    seal(d, 1500, 470, 190, stamp)
    d.text((x, H - 90), TAG, font=font(26), fill=MUTED)
    return img


def overlay(img: Image.Image, label: str, caption: str) -> Image.Image:
    base = img.convert("RGBA")
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    # Nhãn cảnh (trên trái) + nhãn dữ liệu mô phỏng (trên phải)
    f_label = font(30, True)
    lw = int(d.textlength(label, font=f_label))
    lx = (W - lw - 40) // 2  # giữa thanh trên cùng — không che logo/điều hướng của Console
    d.rectangle(
        (lx, 12, lx + lw + 40, 12 + 56),
        fill=(12, 18, 34, 235),
        outline=(139, 124, 246, 255),
        width=2,
    )
    d.text((lx + 20, 40), label, font=f_label, fill=PAPER, anchor="lm")
    f_tag = font(22)
    tw = int(d.textlength(TAG, font=f_tag))
    d.rectangle((W - tw - 64, 24, W - 24, 70), fill=(12, 18, 34, 210))
    d.text((W - 44, 47), TAG, font=f_tag, fill=MUTED, anchor="rm")
    # Phụ đề (dưới): tối đa 2 dòng
    f_cap = font(36)
    lines = wrap(d, caption, f_cap, W - 360)[:2]
    box_h = 40 + 54 * len(lines)
    top = H - box_h - 40
    d.rectangle((140, top, W - 140, top + box_h), fill=(8, 12, 24, 215))
    for i, line in enumerate(lines):
        d.text(
            (W // 2, top + 20 + 27 + 54 * i), line, font=f_cap, fill=(245, 247, 251), anchor="mm"
        )
    return Image.alpha_composite(base, layer).convert("RGB")


def phone_canvas(shot: Image.Image, backdrop: Image.Image | None) -> Image.Image:
    """Màn hình điện thoại đặt giữa khung 1920×1080, viền máy bo góc, nền là cảnh trước làm mờ."""
    canvas = (
        backdrop.filter(ImageFilter.GaussianBlur(18)).point(lambda v: int(v * 0.45))
        if backdrop is not None
        else Image.new("RGB", (W, H), INK)
    )
    target_h = 800  # chừa chỗ cho phụ đề bên dưới
    scale = target_h / shot.height
    screen = shot.resize((int(shot.width * scale), target_h), Image.LANCZOS)
    sx, sy = (W - screen.width) // 2, 96
    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle(
        (sx - 18, sy - 18, sx + screen.width + 18, sy + target_h + 18),
        radius=46,
        fill=(5, 7, 12),
        outline=(60, 70, 96),
        width=3,
    )
    mask = Image.new("L", screen.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, screen.width, screen.height), radius=34, fill=255)
    canvas.paste(screen, (sx, sy), mask)
    return canvas


@lru_cache(maxsize=64)
def load(file: str) -> Image.Image:
    return Image.open(OUT / "frames" / file).convert("RGB")


def main() -> None:
    tl = json.loads((OUT / "timeline.json").read_text("utf-8"))
    by_src: dict[str, list[dict[str, object]]] = {}
    for f in sorted(tl["frames"], key=lambda f: f["t"]):
        by_src.setdefault(str(f["source"]), []).append(f)
    times = {k: [float(f["t"]) for f in v] for k, v in by_src.items()}  # type: ignore[arg-type]

    out = OUT / "argus-demo.mp4"
    writer = imageio_ffmpeg.write_frames(
        str(out),
        (W, H),
        fps=FPS,
        codec="libx264",
        pix_fmt_out="yuv420p",
        output_params=["-crf", "20", "-preset", "medium", "-movflags", "+faststart"],
        macro_block_size=8,
    )
    writer.send(None)
    total = 0

    def emit(
        img: Image.Image, seconds: float, fade_in: bool = False, fade_out: bool = False
    ) -> None:
        nonlocal total
        n = max(1, round(seconds * FPS))
        arr = np.asarray(img, dtype=np.uint8)
        for k in range(n):
            a = 1.0
            if fade_in and k < 12:
                a = (k + 1) / 12
            if fade_out and k >= n - 12:
                a = min(a, (n - k) / 12)
            frame = arr if a >= 1 else (arr.astype(np.float32) * a).astype(np.uint8)
            writer.send(np.ascontiguousarray(frame))
            total += 1

    intro = card(
        "ARGUS",
        [
            "Giám sát thi có kiểm chứng",
            "Phòng thi có hai giám thị cho ba mươi thí sinh.",
            "ARGUS giúp họ thấy điều mắt thường bỏ sót — và để họ quyết định.",
        ],
        "HỢP LỆ",
    )
    emit(intro, 8, fade_in=True, fade_out=True)
    poster: Image.Image | None = None
    last_desktop: Image.Image | None = None
    for seg in tl["segments"]:
        src = str(seg["source"])
        start, end = float(seg["start"]), float(seg["end"])
        frames, ts = by_src.get(src, []), times.get(src, [])
        n = max(1, round((end - start) * FPS))
        cache_key: str | None = None
        composed: Image.Image | None = None
        for k in range(n):
            t = start + k / FPS
            i = bisect.bisect_right(ts, t) - 1
            if i < 0:
                i = bisect.bisect_left(ts, start) if ts else -1
            if i < 0 or i >= len(frames):
                continue
            file = str(frames[i]["file"])
            if file != cache_key:
                shot = load(file)
                if src == "phone":
                    composed = overlay(
                        phone_canvas(shot, last_desktop), str(seg["label"]), str(seg["caption"])
                    )
                else:
                    if shot.size != (W, H):
                        shot = shot.resize((W, H), Image.LANCZOS)
                    last_desktop = shot
                    composed = overlay(shot, str(seg["label"]), str(seg["caption"]))
                cache_key = file
                if poster is None and src == "desktop" and k > 2 * FPS:
                    poster = composed
            fade = 6
            if composed is not None:
                arr = np.asarray(composed, dtype=np.uint8)
                a = min(1.0, (k + 1) / fade, (n - k) / fade)
                writer.send(
                    np.ascontiguousarray(
                        arr if a >= 1 else (arr.astype(np.float32) * a).astype(np.uint8)
                    )
                )
                total += 1
    outro = card(
        "ARGUS",
        [
            "Chạy trên máy chủ của trường",
            "Đúng Luật Bảo vệ dữ liệu cá nhân 2025 · mã nguồn AGPL-3.0",
            "Mời trường bạn thí điểm ở chế độ bóng: cảnh báo không dùng để xử lý thí sinh.",
        ],
        "ĐÃ KÝ",
    )
    emit(outro, 8, fade_in=True, fade_out=True)
    writer.close()
    if poster is not None:
        poster.save(OUT / "argus-demo-poster.jpg", quality=90)
    print(f"✓ {out} — {total / FPS:.1f} s, {out.stat().st_size / 1e6:.1f} MB, {total} khung")


if __name__ == "__main__":
    main()
