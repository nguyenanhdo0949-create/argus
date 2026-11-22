"""Trang đề mẫu (tổng hợp) để kiểm thử/đánh giá — nội dung giả, không phải đề thật."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

FONT_DIR = (
    Path(__file__).resolve().parents[4] / "apps" / "api" / "src" / "argus_api" / "assets" / "fonts"
)
STEMS = [
    "Trong Python, kiểu dữ liệu nào là bất biến?",
    "Kết quả của biểu thức len(set([1, 2, 2, 3])) là bao nhiêu?",
    "Câu lệnh nào dùng để bắt ngoại lệ trong Python?",
    "Độ phức tạp thời gian của tìm kiếm nhị phân là gì?",
    "Từ khóa nào dùng để định nghĩa hàm?",
    "Cấu trúc dữ liệu nào hoạt động theo nguyên tắc LIFO?",
    "Phương thức nào thêm phần tử vào cuối danh sách?",
    "Giá trị của 7 // 2 trong Python 3 là bao nhiêu?",
    "Module nào dùng để làm việc với biểu thức chính quy?",
    "Hàm nào trả về độ dài của một chuỗi?",
    "Kiểu nào dùng để lưu cặp khóa – giá trị?",
    "Vòng lặp nào thích hợp khi biết trước số lần lặp?",
]
OPTIONS = [
    ("tuple", "list", "dict", "set"),
    ("2", "3", "4", "1"),
    ("try/except", "if/else", "for/in", "with/as"),
]


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    p = FONT_DIR / ("BeVietnamPro-Bold.ttf" if bold else "BeVietnamPro-Regular.ttf")
    return ImageFont.truetype(str(p), size) if p.exists() else ImageFont.load_default(size)


def exam_page(width: int = 1240, height: int = 1754, seed: int = 0) -> np.ndarray:
    """A4 ở ~150 dpi: tiêu đề + 12 câu trắc nghiệm 4 phương án, nền trắng, chữ đen."""
    rng = np.random.default_rng(seed)
    img = Image.new("RGB", (width, height), "white")
    d = ImageDraw.Draw(img)
    m = int(width * 0.08)
    d.text(
        (m, int(height * 0.04)),
        "TRƯỜNG CAO ĐẲNG MÔ PHỎNG — ĐỀ KIỂM TRA CUỐI KỲ",
        font=_font(30, True),
        fill="black",
    )
    d.text(
        (m, int(height * 0.04) + 44),
        "Môn: Lập trình Python · Thời gian: 45 phút · Mã đề 102",
        font=_font(24),
        fill="black",
    )
    d.line((m, int(height * 0.04) + 90, width - m, int(height * 0.04) + 90), fill="black", width=2)
    y = int(height * 0.04) + 120
    body, small = _font(25), _font(23)
    for i, stem in enumerate(STEMS):
        d.text((m, y), f"Câu {i + 1}. {stem}", font=body, fill="black")
        y += 40
        opts = OPTIONS[int(rng.integers(len(OPTIONS)))]
        for j, o in enumerate(opts):
            d.text(
                (m + 40 + j * (width - 2 * m - 40) // 4, y),
                f"{'ABCD'[j]}. {o}",
                font=small,
                fill="black",
            )
        y += 72
        if y > height - 120:
            break
    d.text((m, height - 70), "— Hết —", font=_font(22), fill="black")
    return np.asarray(img)
