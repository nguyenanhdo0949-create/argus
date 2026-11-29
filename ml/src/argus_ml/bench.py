"""Chạy bộ kiểm chứng: sinh dữ liệu → `argus-edge replay` (đúng bản phát hành) → đánh giá → báo cáo."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from argus_ml import synth
from argus_ml.calibration import choose_threshold, threshold_curve
from argus_ml.evaluate import VideoResult, load_predictions, match_video, summarize
from argus_ml.labels import GroundTruth

EDGE_EXE = (
    synth.ROOT
    / "apps"
    / "edge-agent"
    / ".venv"
    / "Scripts"
    / ("argus-edge.exe" if sys.platform == "win32" else "argus-edge")
)


def replay(
    video: Path, cfg: Path, events: Path, fps: float = 8.0, provider: str = "auto"
) -> dict[str, Any]:
    cmd = [
        str(EDGE_EXE),
        "replay",
        str(video),
        "--config",
        str(cfg),
        "--fps",
        str(fps),
        "--events",
        str(events),
        "--t0",
        str(synth.T0),
        "--provider",
        provider,
        "--no-face",
    ]
    started = time.perf_counter()
    cp = subprocess.run(  # noqa: S603 — đường dẫn cố định trong repo
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**__import__("os").environ, "ARGUS_EDGE_MODELS_DIR": str(synth.ROOT / "models")},
        check=False,
    )
    if cp.returncode != 0:
        raise RuntimeError(f"replay lỗi ({cp.returncode}): {cp.stderr[-800:]}")
    out = json.loads(cp.stdout[cp.stdout.index("{") :])
    out["wall_s"] = round(time.perf_counter() - started, 2)
    return out


def run(out_dir: Path, fps: float = 8.0, provider: str = "auto") -> dict[str, Any]:
    items = synth.build(out_dir / "data")
    results: list[VideoResult] = []
    per: list[dict[str, Any]] = []
    for sc, video, gt_path, cfg in items:
        ev = out_dir / "pred" / f"{sc.name}.jsonl"
        ev.parent.mkdir(parents=True, exist_ok=True)
        stats = replay(video, cfg, ev, fps, provider)
        gt = GroundTruth.load(gt_path)
        r = match_video(gt, load_predictions(ev, synth.T0))
        results.append(r)
        per.append(
            {
                "scenario": sc.name,
                "note": sc.note,
                "expected": [f"{e.behavior}@{e.t_start:g}–{e.t_end:g}s" for e in gt.events]
                or ["không có (âm tính)"],
                "tp": sum(r.tp.values()),
                "fp": sum(r.fp.values()),
                "fn": sum(r.fn.values()),
                "false_alerts": [f"{p.behavior}@{p.start:.1f}s" for p in r.false_alerts],
                "latency_s": {k: [round(x, 2) for x in v] for k, v in r.latency.items()},
                "proc_fps": stats.get("proc_fps"),
                "timings_ms": stats.get("timings_ms"),
            }
        )
    summary = summarize(results, boot=2000)
    hours = sum(r.hours for r in results)
    curves = {}
    for beh in sorted({b for r in results for b, _, _ in r.scored}):
        scored = [(s, ok) for r in results for b, s, ok in r.scored if b == beh]
        n_pos = sum(r.tp[beh] + r.fn[beh] for r in results)
        curve = threshold_curve(scored, n_pos, hours)
        curves[beh] = {"curve": curve, "at_faph_0_5": choose_threshold(curve, 0.5)}
    report = {
        "benchmark": "ARGUS-SYNTH v1",
        "fps": fps,
        "provider": provider,
        "summary": summary,
        "scenarios": per,
        "threshold_curves": curves,
    }
    (out_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), "utf-8")
    return report
