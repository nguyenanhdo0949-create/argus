"""Tổng hợp soak test (P6.3): ổn định theo thời gian của Core (Locust), Edge (dòng thời gian khung/s) và bộ nhớ tiến trình.

python tests/load/soak_report.py            # đọc var/load/soak_stats_history.csv, var/bench/soak-edge.json, var/load/soak-procs.csv
"""

from __future__ import annotations

import csv
import json
import statistics
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def slope_per_hour(points: list[tuple[float, float]]) -> float:
    """Hệ số góc bình phương tối thiểu (đơn vị/giờ) — phát hiện rò rỉ bộ nhớ."""
    if len(points) < 3:
        return 0.0
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    den = sum((x - mx) ** 2 for x in xs)
    return (
        3600 * sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / den if den else 0.0
    )


def core() -> None:
    rows = [
        r
        for r in csv.DictReader((ROOT / "var/load/soak_stats_history.csv").open(encoding="utf-8"))
        if r["Name"] == "Aggregated" and float(r["Requests/s"] or 0) > 0
    ]
    t0 = int(rows[0]["Timestamp"])
    by_min: dict[int, list[dict[str, str]]] = defaultdict(list)
    for r in rows:
        by_min[(int(r["Timestamp"]) - t0) // 60].append(r)
    mins = sorted(by_min)

    def window(ms: list[int]) -> tuple[float, float, int]:
        rs = [r for m in ms for r in by_min[m]]
        return (
            statistics.fmean(float(r["Requests/s"]) for r in rs),
            statistics.fmean(float(r["95%"]) for r in rs if r["95%"] != "N/A"),
            int(rs[-1]["Total Failure Count"]),
        )

    first, last = window(mins[1:6]), window(mins[-5:])
    total = rows[-1]
    print(
        f"Core: {len(mins)} phút · tổng {total['Total Request Count']} yêu cầu · lỗi {total['Total Failure Count']}"
    )
    print(
        f"  5 phút đầu: {first[0]:.1f} yc/s, p95 {first[1]:.0f} ms · 5 phút cuối: {last[0]:.1f} yc/s, p95 {last[1]:.0f} ms"
    )


def edge() -> None:
    d = json.loads((ROOT / "var/bench/soak-edge.json").read_text("utf-8"))["runs"][0]
    tl = d["timeline"]
    f5, l5 = tl[1:6], tl[-5:]
    print(
        f"Edge: {d['cameras']} camera · {len(tl)} phút · tổng {d['total_fps']} khung/s · thấp nhất {d['min_fps']} · Jain {d['jain']}"
    )
    print(
        f"  5 phút đầu: {statistics.fmean(m['fps'] for m in f5):.1f} khung/s, tuổi khung p95 {statistics.fmean(m['age_ms_p95'] for m in f5):.0f} ms"
        f" · 5 phút cuối: {statistics.fmean(m['fps'] for m in l5):.1f} khung/s, {statistics.fmean(m['age_ms_p95'] for m in l5):.0f} ms"
    )


def procs() -> None:
    series: dict[tuple[str, str], list[tuple[float, float, float]]] = defaultdict(list)
    with (ROOT / "var/load/soak-procs.csv").open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            t = datetime.fromisoformat(r["time"]).timestamp()
            mem = float(r["private_mb"] or r["ws_mb"] or 0)
            series[(r["role"], r["id"])].append((t, mem, float(r["handles"] or 0)))
    for (role, pid), pts in sorted(series.items()):
        if len(pts) < 5:
            continue
        mem = [(t, m) for t, m, _ in pts]
        warm = mem[len(mem) // 5 :]  # bỏ 20% đầu (khởi động, nạp mô hình)
        handles = [h for _, _, h in pts]
        extra = f" · handle {int(handles[0])}→{int(handles[-1])}" if role == "edge" else ""
        print(
            f"  {role:<9} {pid:<22} bộ nhớ {mem[0][1]:.0f}→{mem[-1][1]:.0f} MB · độ dốc sau khởi động {slope_per_hour(warm):+.0f} MB/giờ{extra}"
        )


if __name__ == "__main__":
    core()
    edge()
    print("Tài nguyên:")
    procs()
