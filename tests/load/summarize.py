"""Tổng hợp kết quả Locust (var/load/<tiền tố>-u<N>_stats.csv) thành bảng Markdown theo bậc tải.

python tests/load/summarize.py w1          # các bậc của lần chạy 1 worker
"""

from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main(prefix: str) -> None:
    files = sorted(
        (ROOT / "var" / "load").glob(f"{prefix}-u*_stats.csv"),
        key=lambda p: int(re.search(r"-u(\d+)_", p.name).group(1)),
    )  # type: ignore[union-attr]
    print(
        "| Người dùng | Yêu cầu/s | Lỗi | p50 ms | p95 ms | p99 ms | Lô sự kiện p95 | Console vụ việc p95 |"
    )
    print("|---:|---:|---:|---:|---:|---:|---:|---:|")
    for f in files:
        rows = {r["Name"]: r for r in csv.DictReader(f.open(encoding="utf-8"))}
        a = rows["Aggregated"]
        n = int(re.search(r"-u(\d+)_", f.name).group(1))  # type: ignore[union-attr]
        req, fail = int(a["Request Count"]), int(a["Failure Count"])
        ev = rows.get("edge: lô sự kiện", {}).get("95%", "-")
        inc = rows.get("console: vụ việc của ca", {}).get("95%", "-")
        print(
            f"| {n} | {float(a['Requests/s']):.1f} | {100 * fail / max(req, 1):.2f}% | {a['50%']} | {a['95%']} | {a['99%']} | {ev} | {inc} |"
        )


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "w1")
