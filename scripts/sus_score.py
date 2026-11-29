"""Tính điểm SUS (System Usability Scale) từ phiếu thí điểm — docs/pilot/sus.md.

    uv run python scripts/sus_score.py var/pilot/sus.csv [--out var/pilot/sus-report.md]

CSV: respondent,role,q1,...,q10 (mức 1–5). Phiếu thiếu câu/ngoài thang bị loại và được đếm riêng — không đoán.
"""

from __future__ import annotations

import argparse
import csv
import math
import statistics
import sys
from dataclasses import dataclass
from pathlib import Path

# Thang hạng Sauro–Lewis (curved grading scale) — (ngưỡng dưới, hạng)
GRADES: list[tuple[float, str]] = [
    (84.1, "A+"),
    (80.8, "A"),
    (78.9, "A-"),
    (77.2, "B+"),
    (74.1, "B"),
    (72.6, "B-"),
    (71.1, "C+"),
    (65.0, "C"),
    (62.7, "C-"),
    (51.7, "D"),
    (0.0, "F"),
]

# Giá trị tới hạn t hai phía 95% theo bậc tự do (df ≥ 30 dùng xấp xỉ chuẩn 1,96 — sai số < 2%)
_T95 = {
    1: 12.706,
    2: 4.303,
    3: 3.182,
    4: 2.776,
    5: 2.571,
    6: 2.447,
    7: 2.365,
    8: 2.306,
    9: 2.262,
    10: 2.228,
    11: 2.201,
    12: 2.179,
    13: 2.160,
    14: 2.145,
    15: 2.131,
    16: 2.120,
    17: 2.110,
    18: 2.101,
    19: 2.093,
    20: 2.086,
    21: 2.080,
    22: 2.074,
    23: 2.069,
    24: 2.064,
    25: 2.060,
    26: 2.056,
    27: 2.052,
    28: 2.048,
    29: 2.045,
}


def sus_score(answers: list[int]) -> float:
    """Điểm SUS 0–100 của một phiếu (10 câu, mức 1–5)."""
    if len(answers) != 10 or any(a not in (1, 2, 3, 4, 5) for a in answers):
        raise ValueError("Phiếu SUS phải có đúng 10 câu, mỗi câu mức 1–5")
    total = sum((a - 1) if i % 2 == 0 else (5 - a) for i, a in enumerate(answers))
    return total * 2.5


def grade(score: float) -> str:
    return next(g for lo, g in GRADES if score >= lo)


@dataclass
class Summary:
    n: int
    mean: float
    sd: float
    ci_low: float
    ci_high: float
    median: float


def summarize(scores: list[float]) -> Summary:
    n = len(scores)
    if n == 0:
        raise ValueError("Không có phiếu hợp lệ")
    mean = statistics.fmean(scores)
    sd = statistics.stdev(scores) if n > 1 else 0.0
    half = (_T95.get(n - 1, 1.96) * sd / math.sqrt(n)) if n > 1 else float("nan")
    return Summary(
        n, mean, sd, max(0.0, mean - half), min(100.0, mean + half), statistics.median(scores)
    )


def load(path: Path) -> tuple[list[tuple[str, str, float]], list[str]]:
    rows: list[tuple[str, str, float]] = []
    rejected: list[str] = []
    with path.open(encoding="utf-8-sig", newline="") as f:
        for i, r in enumerate(csv.DictReader(f), start=2):
            rid = (r.get("respondent") or f"dòng {i}").strip()
            try:
                answers = [int((r.get(f"q{k}") or "").strip()) for k in range(1, 11)]
                rows.append(
                    (rid, (r.get("role") or "").strip() or "(không ghi)", sus_score(answers))
                )
            except ValueError:
                rejected.append(rid)
    return rows, rejected


def report(rows: list[tuple[str, str, float]], rejected: list[str]) -> str:
    s = summarize([x[2] for x in rows])
    lines = [
        "# Kết quả SUS",
        "",
        f"Phiếu hợp lệ: **{s.n}**"
        + (
            f" · bị loại (thiếu câu/ngoài thang): {len(rejected)} ({', '.join(rejected)})"
            if rejected
            else ""
        ),
        "",
        "| Chỉ số | Giá trị |",
        "|---|---:|",
        f"| Trung bình | **{s.mean:.1f}** (hạng {grade(s.mean)}) |",
        f"| Khoảng tin cậy 95% | {s.ci_low:.1f} – {s.ci_high:.1f} |"
        if s.n > 1
        else "| Khoảng tin cậy 95% | — (1 phiếu) |",
        f"| Độ lệch chuẩn | {s.sd:.1f} |",
        f"| Trung vị | {s.median:.1f} |",
        "",
        "| Vai trò | n | Trung bình | Hạng |",
        "|---|---:|---:|---|",
    ]
    for role in sorted({x[1] for x in rows}):
        sc = [x[2] for x in rows if x[1] == role]
        lines.append(
            f"| {role} | {len(sc)} | {statistics.fmean(sc):.1f} | {grade(statistics.fmean(sc))} |"
        )
    if s.n < 8:
        lines += [
            "",
            f"> Chỉ có {s.n} phiếu — khoảng tin cậy rộng, chưa đủ để kết luận (khuyến nghị ≥ 8).",
        ]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("csv", type=Path)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    rows, rejected = load(a.csv)
    if not rows:
        print("Không có phiếu hợp lệ", file=sys.stderr)
        return 1
    text = report(rows, rejected)
    print(text)
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(text, "utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
