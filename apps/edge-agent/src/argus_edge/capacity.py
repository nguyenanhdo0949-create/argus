"""Đo sức chứa nhiều camera trên phần cứng hiện tại (P6.3) — pipeline thật, nguồn phát lại theo thời gian thực.

Mỗi camera là một `LiveSource("file:…")` (giải mã thật, 25 khung/s, lặp lại) + một `CameraPipeline` dùng chung bộ mô
hình — giống hệt Edge khi chạy ca thi, chỉ bỏ phần gửi Core. So sánh hai chế độ:
- `allocator=False`: mỗi luồng tự chạy `target_fps` và tranh khóa bộ suy luận (hành vi trước P6.3);
- `allocator=True`: tốc độ do bộ phân bổ "đổ nước" cấp (argus_vision.scheduler).
Chỉ số: khung/s đạt được từng camera, độ công bằng Jain, chi phí mỗi khung, tuổi khung khi có kết quả (độ trễ phát hiện).
"""

from __future__ import annotations

import os
import statistics
import threading
import time
from pathlib import Path
from typing import Any

from argus_contracts import CameraConfig
from argus_vision.pipeline import CameraPipeline, Models
from argus_vision.runtime import INFER_CLOCK
from argus_vision.scheduler import RateAllocator

from argus_edge.camera import LiveSource
from argus_edge.replay import default_config


def _pct(xs: list[float], q: float) -> float:
    return sorted(xs)[min(len(xs) - 1, int(q * (len(xs) - 1)))] if xs else 0.0


def run(
    videos: list[Path],
    models: Models,
    cameras: int,
    seconds: float = 30.0,
    target_fps: float = 8.0,
    allocator: bool = True,
    budget: float = 0.9,
    warmup_s: float = 5.0,
    suspects: int = 0,
    suspect_weight: float = 2.0,
) -> dict[str, Any]:
    """Camera i phát video videos[i mod n]; `suspects` camera đầu mang trọng số ưu tiên (phòng có nghi vấn mở)."""
    cfg = default_config(time.time())
    cams = [
        CameraConfig(
            camera_id=f"cam-{i + 1}", source=f"file:{videos[i % len(videos)]}", role="room_front"
        )
        for i in range(cameras)
    ]
    weight = {c.camera_id: (suspect_weight if i < suspects else 1.0) for i, c in enumerate(cams)}
    cfg = cfg.model_copy(update={"cameras": cams})
    rates = RateAllocator(budget=budget) if allocator else None
    stop, measuring = threading.Event(), threading.Event()
    done: dict[str, list[tuple[float, float, float, float]]] = {
        c.camera_id: [] for c in cams
    }  # (thời điểm, đồng hồ s, tuổi khung s, giữ suy luận s)

    def loop(cam: CameraConfig, src: LiveSource, pipe: CameraPipeline) -> None:
        key, last_seq, last_proc = cam.camera_id, 0, 0.0
        if rates:
            rates.register(key, hi=target_fps, weight=weight[key])
        while not stop.is_set():
            period = 1.0 / (rates.rate(key) if rates else target_fps)
            got = src.latest(last_seq)
            if got is None or time.time() - last_proc < period:
                stop.wait(0.005)
                continue
            frame, ts, last_seq = got
            last_proc = time.time()
            t = time.perf_counter()
            obs = pipe.process(frame, ts, set())
            cost = time.perf_counter() - t
            if rates:
                rates.observe(key, obs.timings_ms.get("infer", cost * 1000) / 1000)
            if measuring.is_set():
                done[key].append(
                    (
                        time.monotonic(),
                        cost,
                        time.time() - ts,
                        obs.timings_ms.get("infer", 0.0) / 1000,
                    )
                )

    sources = [LiveSource(c.source, c.camera_id, max_fps=1.5 * target_fps).start() for c in cams]
    threads = [
        threading.Thread(target=loop, args=(c, s, CameraPipeline(c, cfg, models)), daemon=True)
        for c, s in zip(cams, sources, strict=True)
    ]
    for th in threads:
        th.start()
    time.sleep(warmup_s)
    busy0, cpu0 = INFER_CLOCK.total(), time.process_time()
    measuring.set()
    t0 = time.monotonic()
    time.sleep(seconds)
    measuring.clear()
    elapsed = time.monotonic() - t0
    infer_util = (INFER_CLOCK.total() - busy0) / elapsed
    cpu_util = (time.process_time() - cpu0) / elapsed / (os.cpu_count() or 1)
    stop.set()
    for th in threads:
        th.join(timeout=10)
    for s in sources:
        s.stop()

    per: dict[str, dict[str, Any]] = {}
    for key, rows in done.items():
        per[key] = {
            "video": Path(next(c.source for c in cams if c.camera_id == key)[5:]).name,
            "weight": weight[key],
            "fps": round(len(rows) / elapsed, 2),
            "cost_ms_p50": round(1000 * _pct([r[1] for r in rows], 0.5), 1),
            "cost_ms_p95": round(1000 * _pct([r[1] for r in rows], 0.95), 1),
            "infer_ms_p50": round(1000 * _pct([r[3] for r in rows], 0.5), 1),
            "age_ms_p95": round(1000 * _pct([r[2] for r in rows], 0.95), 1),
        }
    # Dòng thời gian theo phút (soak): thông lượng tổng + tuổi khung p95 — phát hiện suy giảm/rò bộ nhớ theo thời gian
    timeline = []
    for m in range(int(elapsed // 60)):
        lo_t, hi_t = t0 + 60 * m, t0 + 60 * (m + 1)
        rows_m = [r for rs in done.values() for r in rs if lo_t <= r[0] < hi_t]
        timeline.append(
            {
                "minute": m + 1,
                "fps": round(len(rows_m) / 60, 2),
                "age_ms_p95": round(1000 * _pct([r[2] for r in rows_m], 0.95), 1),
            }
        )
    fps: list[float] = [p["fps"] for p in per.values()]
    jain = (sum(fps) ** 2) / (len(fps) * sum(f * f for f in fps)) if any(fps) else 0.0
    out: dict[str, Any] = {
        "cameras": cameras,
        "allocator": allocator,
        "target_fps": target_fps,
        "total_fps": round(sum(fps), 2),
        "min_fps": round(min(fps), 2),
        "max_fps": round(max(fps), 2),
        "jain": round(jain, 4),
        "cost_ms_p50": round(statistics.median([p["cost_ms_p50"] for p in per.values()]), 1),
        "infer_ms_p50": round(statistics.median([p["infer_ms_p50"] for p in per.values()]), 1),
        "infer_util": round(infer_util, 3),  # tỷ lệ thời gian bộ suy luận bận
        "cpu_util": round(cpu_util, 3),  # CPU tiến trình / tổng số lõi logic
        "age_ms_p95": round(max(p["age_ms_p95"] for p in per.values()), 1),
        "per_camera": per,
        "timeline": timeline,
    }
    if rates:
        snap = rates.snapshot()
        out |= {
            "allocated_fps": round(min(c["fps"] for c in snap["cameras"].values()), 2),
            "feedback_cap_fps": snap["feedback_cap_fps"],
            "overloaded": snap["overloaded"],
        }
    return out
