"""Đánh giá tái lập watermark đề thi (P5.8, R&D) trên trang đề tổng hợp (A4 ~150 dpi).

Mỗi kiểu tấn công: nhiều lượt với mã bản in ngẫu nhiên; thành công = truy ra ĐÚNG mã (qua CRC-32).
Nhận nhầm: chạy cùng quy trình trên trang KHÔNG có watermark — mọi mã giải ra đều là nhận nhầm.
Độ ẩn: PSNR và SSIM so với trang gốc đã đưa nền về tông giấy 250 (tông giấy là chủ ý, không phải nhiễu).
"""

from __future__ import annotations

import io
import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
from argus_watermark import embed, extract, trace
from argus_watermark.core import to_luma
from argus_watermark.sample import exam_page
from PIL import Image, ImageFilter
from scipy.ndimage import gaussian_filter

ROOT = Path(__file__).resolve().parents[3]
KEY = b"khoa-danh-gia-tai-lap-argus-wm"
SIZE = (1240, 1754)
Attack = Callable[[np.ndarray, np.random.Generator], np.ndarray]


def _jpeg(a: np.ndarray, q: int) -> np.ndarray:
    b = io.BytesIO()
    Image.fromarray(a).save(b, "JPEG", quality=q)
    return np.asarray(Image.open(b).convert("RGB"))


def _resize(a: np.ndarray, f: float) -> np.ndarray:
    h, w = a.shape[:2]
    return np.asarray(
        Image.fromarray(a).resize(
            (max(8, int(w * f)), max(8, int(h * f))), Image.Resampling.BILINEAR
        )
    )


def _crop(a: np.ndarray, frac: float, rng: np.random.Generator) -> np.ndarray:
    h, w = a.shape[:2]
    ch, cw = int(h * frac), int(w * frac)
    y, x = int(rng.integers(0, h - ch)), int(rng.integers(0, w - cw))
    return a[y : y + ch, x : x + cw]


def _noise(a: np.ndarray, sigma: float, rng: np.random.Generator) -> np.ndarray:
    return np.clip(a + rng.normal(0, sigma, a.shape), 0, 255).astype(np.uint8)


def _screenshot(a: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Chụp màn hình lan truyền: tỉ lệ ngẫu nhiên 0,6–1,6, cắt 60–80%, JPEG 60–85."""
    b = _resize(a, float(rng.uniform(0.6, 1.6)))
    return _jpeg(_crop(b, float(rng.uniform(0.6, 0.8)), rng), int(rng.integers(60, 86)))


def _print_scan(a: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Mô phỏng thô in–quét: mờ quang học σ≈1 px, nhiễu cảm biến σ=4, JPEG 85 (không có méo hình học)."""
    blurred = np.asarray(Image.fromarray(a).filter(ImageFilter.GaussianBlur(1.0)))
    return _jpeg(_noise(blurred, 4.0, rng), 85)


def _rotate(a: np.ndarray, deg: float) -> np.ndarray:
    return np.asarray(
        Image.fromarray(a).rotate(
            deg, resample=Image.Resampling.BILINEAR, fillcolor=(255, 255, 255)
        )
    )


#: (tên, tấn công, có biết khổ gốc không) — "biết khổ" ⇒ đưa ảnh về khổ trang trước khi giải
ATTACKS: list[tuple[str, Attack, bool]] = [
    ("Không biến đổi", lambda a, r: a, True),
    ("JPEG chất lượng 90", lambda a, r: _jpeg(a, 90), True),
    ("JPEG chất lượng 75", lambda a, r: _jpeg(a, 75), True),
    ("JPEG chất lượng 50", lambda a, r: _jpeg(a, 50), True),
    ("JPEG chất lượng 30", lambda a, r: _jpeg(a, 30), True),
    ("Nhiễu Gauss σ = 6", lambda a, r: _noise(a, 6.0, r), True),
    (
        "Đổi tương phản/độ sáng",
        lambda a, r: np.clip(a.astype(float) * 0.75 + 30, 0, 255).astype(np.uint8),
        True,
    ),
    ("Thu nhỏ 0,5× (biết khổ gốc)", lambda a, r: _resize(a, 0.5), True),
    ("Phóng 1,5× (biết khổ gốc)", lambda a, r: _resize(a, 1.5), True),
    ("Cắt giữ 50% cạnh (vị trí ngẫu nhiên)", lambda a, r: _crop(a, 0.5, r), False),
    ("Cắt giữ 25% cạnh (vị trí ngẫu nhiên)", lambda a, r: _crop(a, 0.25, r), False),
    ("Chụp màn hình lan truyền (tỉ lệ lạ + cắt + JPEG)", _screenshot, False),
    ("In–quét mô phỏng (mờ + nhiễu + JPEG)", _print_scan, True),
    ("Xoay 1° (chưa nắn thẳng)", lambda a, r: _rotate(a, 1.0), True),
]


def ssim(a: np.ndarray, b: np.ndarray) -> float:
    x, _ = to_luma(a)
    y, _ = to_luma(b)
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    mx, my = gaussian_filter(x, 1.5), gaussian_filter(y, 1.5)
    sxx = gaussian_filter(x * x, 1.5) - mx * mx
    syy = gaussian_filter(y * y, 1.5) - my * my
    sxy = gaussian_filter(x * y, 1.5) - mx * my
    m = ((2 * mx * my + c1) * (2 * sxy + c2)) / ((mx * mx + my * my + c1) * (sxx + syy + c2))
    return float(m.mean())


def run(out_dir: Path, trials: int = 6, seed: int = 21) -> dict[str, Any]:
    t0 = time.perf_counter()
    rng = np.random.default_rng(seed)
    pages = [exam_page(seed=s) for s in range(3)]
    vis = []
    rows = []
    for name, attack, known_size in ATTACKS:
        ok = wrong = 0
        confs, secs = [], []
        for k in range(trials):
            page = pages[k % len(pages)]
            cid = int(rng.integers(0, 2**32))
            marked = embed(page, cid, KEY)
            if name == "Không biến đổi":
                toned = np.rint(page.astype(float) * 250 / 255).astype(np.uint8)
                mse = float(np.mean((toned.astype(float) - marked.astype(float)) ** 2))
                vis.append((10 * np.log10(255**2 / mse), ssim(toned, marked)))
            attacked = attack(marked, rng)
            ts = time.perf_counter()
            if known_size:
                res = extract(attacked, KEY, size=SIZE)
            else:
                res, _ = trace(attacked, KEY)
            secs.append(time.perf_counter() - ts)
            if res.copy_id == cid:
                ok += 1
                confs.append(res.confidence)
            elif res.copy_id is not None:
                wrong += 1
        rows.append(
            {
                "attack": name,
                "success": ok,
                "wrong": wrong,
                "trials": trials,
                "mean_confidence": round(float(np.mean(confs)), 2) if confs else None,
                "mean_seconds": round(float(np.mean(secs)), 1),
            }
        )
    # Nhận nhầm trên trang không có watermark (cùng quy trình truy vết đầy đủ)
    false_hits = 0
    fp_trials = 0
    for page in pages:
        for _name, attack, _ in ATTACKS[:4] + ATTACKS[11:12]:
            fp_trials += 1
            res, _ = trace(attack(page, rng), KEY, sizes=[SIZE])
            false_hits += int(res.copy_id is not None)
    res = {
        "seed": seed,
        "generated_at": time.strftime("%Y-%m-%d %H:%M"),
        "visibility": {
            "psnr_db": round(float(np.mean([v[0] for v in vis])), 2),
            "ssim": round(float(np.mean([v[1] for v in vis])), 4),
        },
        "attacks": rows,
        "false_positive": {"trials": fp_trials, "hits": false_hits},
    }
    res["elapsed_s"] = round(time.perf_counter() - t0, 1)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "watermark_eval.json").write_text(
        json.dumps(res, ensure_ascii=False, indent=1), "utf-8"
    )
    write_md(res, ROOT / "docs" / "evaluation" / "watermark.md")
    return res


def write_md(res: dict[str, Any], path: Path) -> None:
    rows = "\n".join(
        f"| {r['attack']} | {r['success']}/{r['trials']} | {r['wrong']} | {r['mean_confidence'] if r['mean_confidence'] is not None else '—'} | {r['mean_seconds']} |"
        for r in res["attacks"]
    )
    fp = res["false_positive"]
    v = res["visibility"]
    failed = [r["attack"] for r in res["attacks"] if r["success"] < r["trials"]]
    text = f"""# Đánh giá watermark đề thi (P5.8 — R&D)

> Sinh tự động bởi `argus-ml bench watermark` lúc {res["generated_at"]} (seed {res["seed"]}, {res["elapsed_s"]:.0f} s).
> Trang đề tổng hợp A4 ~150 dpi (1240×1754), nội dung giả; khóa bí mật dùng riêng cho đánh giá.

## Phương pháp

Mỗi bản đề phát cho một thí sinh mang **mã bản in 32 bit ngẫu nhiên** (sổ đăng ký ánh xạ về thí sinh/ca/mã
đề) + CRC-32, nhúng ẩn theo hai kênh trong miền DCT khối 8×8 của độ sáng:

1. **Dải giữa** (11 hệ số), trải phổ theo chip của khóa, biên độ theo che lấp thị giác (vùng chữ mạnh, nền yếu);
2. **DC** của khối nền phẳng ±2 mức trên tông giấy 250 — sống sót JPEG vì JPEG lượng tử DC rất mịn.

Tải tin lặp theo ô 128×128 px phủ cả trang ⇒ giải mã mù được từ một mảnh cắt bất kỳ (dò 64 lệch pixel ×
256 pha ô); ảnh bị đổi tỉ lệ được ước lượng tỉ lệ từ chu kỳ lặp của chính ô watermark (tự tương quan),
CRC-32 xác nhận ứng viên đúng. Khóa sai hoặc ảnh không có watermark ⇒ không giải ra mã nào.

## Độ ẩn

PSNR **{v["psnr_db"]:.1f} dB**, SSIM **{v["ssim"]:.4f}** so với trang gốc ở tông giấy 250. Ở tỉ lệ 1:1 nền giấy có
lấm tấm rất nhẹ khi đặt cạnh bản gốc; ở cỡ xem bình thường không nhận ra.

## Độ bền

| Biến đổi | Truy đúng | Nhận nhầm | Độ tin cậy TB | Thời gian giải TB (s) |
|---|---:|---:|---:|---:|
{rows}

**Nhận nhầm trên trang không có watermark:** {fp["hits"]}/{fp["trials"]} lượt (gồm ảnh gốc, JPEG, chụp màn hình).

## Đọc kết quả và giới hạn

- Bền với các biến đổi **số** điển hình khi đề bị phát tán qua mạng: nén lại JPEG, đổi cỡ, cắt một phần, chụp
  màn hình rồi gửi qua ứng dụng nhắn tin.
- {"Các trường hợp chưa đạt toàn bộ: " + "; ".join(failed) + "." if failed else "Mọi kiểu biến đổi trong bảng đều truy đúng."}
- **Xoay/chụp nghiêng bằng điện thoại**: lưới khối 8×8 bị phá — cần bước nắn thẳng phối cảnh (tìm 4 góc trang
  rồi biến đổi về khổ gốc) trước khi giải; chưa làm ở bản R&D này.
- **In–quét thật** khác mô phỏng (bán sắc của máy in, độ lệch màu, giấy): cần thử với máy in/máy quét thật của
  đơn vị; đề in giấy nên kết hợp thêm cách đánh dấu theo bố cục (dịch dòng/khoảng chữ) vốn bền hơn với in–quét.
- Truy vết chỉ ra **bản in nào** bị lộ, không tự kết luận ai làm lộ: hội đồng thi xác minh theo quy chế.

## Tái lập

```powershell
ml/.venv/Scripts/argus-ml bench watermark --out ml/runs/watermark
```
"""
    path.write_text(text, "utf-8")
