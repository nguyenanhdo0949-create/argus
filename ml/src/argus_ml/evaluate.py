"""Đánh giá mức SỰ KIỆN của pipeline ARGUS so với nhãn chuẩn.

Đầu vào: nhãn `argus.gt.v1` + sự kiện DetectionEvent (JSONL từ `argus-edge replay`, đúng hợp đồng
gửi Core). Các bước:
1. Gom ACTIVE/UPDATED/ENDED cùng `features.episode` thành một **giai đoạn dự đoán**.
2. Ghép dự đoán ↔ nhãn bằng thuật toán Hungary: cùng hành vi, cùng ghế (hoặc cùng là cấp phòng),
   chồng lấn thời gian với dung sai `tol` giây; chi phí 1 − tIoU. Một nhãn chỉ khớp một dự đoán;
   dự đoán thừa cùng nhãn là "trùng" (Core cũng gộp chúng thành một vụ việc) — không tính sai.
3. Dự đoán không khớp và không nằm trong vùng IGNORE là **cảnh báo sai** ⇒ FAPH.
4. Khoảng tin cậy 95% bằng bootstrap theo CỤM VIDEO (sự kiện trong cùng video tương quan).
5. Lát cắt công bằng: recall theo thuộc tính người (Wilson CI).
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
from scipy.optimize import linear_sum_assignment

from argus_ml.labels import GroundTruth, GtEvent

ROOM_LEVEL = {"V16_CAMERA_TAMPER"}


@dataclass
class PredEpisode:
    behavior: str
    start: float
    end: float
    seat: str | None
    score: float
    p: float | None = None
    alert_at: float | None = None
    camera: str | None = None
    episode: str = ""


def _ts(s: str) -> float:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def load_predictions(path: Path | str, t0: float) -> list[PredEpisode]:
    """Gom sự kiện theo giai đoạn; thời gian quy về giây kể từ đầu video (t0 dùng khi replay)."""
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for line in Path(path).read_text("utf-8").splitlines():
        if not line.strip():
            continue
        ev = json.loads(line)
        ep = str(ev.get("features", {}).get("episode") or ev["event_id"])
        groups[(ev["behavior"], ep)].append(ev)
    out: list[PredEpisode] = []
    for (beh, ep), evs in groups.items():
        start = min(_ts(e["ts_start"]) for e in evs) - t0
        ends = [_ts(e["ts_end"]) - t0 for e in evs if e.get("ts_end")]
        active = [e for e in evs if e["state"] == "ACTIVE"]
        alert = None
        if active:
            em = active[0].get("features", {}).get("emitted_at_s")
            alert = float(em) if em is not None else start
        first = evs[0]
        seat = first.get("seat_label") or first.get("features", {}).get("virtual_seat")
        out.append(
            PredEpisode(
                behavior=beh,
                start=start,
                end=max(ends) if ends else start,
                seat=None if beh in ROOM_LEVEL else seat,
                score=max(float(e.get("confidence", 0.0)) for e in evs),
                p=max(
                    (float(e["p_candidate"]) for e in evs if e.get("p_candidate") is not None),
                    default=None,
                ),
                alert_at=alert,
                camera=first.get("features", {}).get("camera_id"),
                episode=ep,
            )
        )
    return sorted(out, key=lambda e: e.start)


def _tiou(a0: float, a1: float, b0: float, b1: float) -> float:
    inter = max(0.0, min(a1, b1) - max(a0, b0))
    union = max(a1, b1) - min(a0, b0)
    return inter / union if union > 0 else 0.0


@dataclass
class VideoResult:
    video: str
    hours: float
    tp: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    fp: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    fn: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    dup: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    latency: dict[str, list[float]] = field(default_factory=lambda: defaultdict(list))
    matched: list[tuple[GtEvent, PredEpisode]] = field(default_factory=list)
    missed: list[GtEvent] = field(default_factory=list)
    false_alerts: list[PredEpisode] = field(default_factory=list)
    scored: list[tuple[str, float, bool]] = field(
        default_factory=list
    )  # (hành vi, điểm, đúng?) cho đường cong ngưỡng


def match_video(gt: GroundTruth, preds: list[PredEpisode], tol: float = 2.0) -> VideoResult:
    gt = gt.normalized()
    ignored_s = sum(max(0.0, i.t_end - i.t_start) for i in gt.ignore)
    res = VideoResult(gt.video, max(1e-9, (gt.duration_s - ignored_s) / 3600.0))
    behaviors = {e.behavior for e in gt.events} | {p.behavior for p in preds}
    for beh in sorted(behaviors):
        gts = [e for e in gt.events if e.behavior == beh]
        ps = [p for p in preds if p.behavior == beh]
        cost = np.full((len(ps), len(gts)), 1e6)
        for i, p in enumerate(ps):
            for j, g in enumerate(gts):
                seat_ok = (
                    (g.seat is None and p.seat is None)
                    if beh in ROOM_LEVEL
                    else (g.seat == p.seat or g.seat is None)
                )
                overlap = min(p.end, g.t_end + tol) - max(p.start, g.t_start - tol) > 0 or (
                    g.t_start - tol <= p.start <= g.t_end + tol
                )
                if seat_ok and overlap:
                    cost[i, j] = 1.0 - _tiou(p.start, p.end, g.t_start, g.t_end)
        pairs: list[tuple[int, int]] = []
        if ps and gts:
            rows, cols = linear_sum_assignment(cost)
            pairs = [(int(r), int(c)) for r, c in zip(rows, cols, strict=True) if cost[r, c] < 1e5]
        mp, mg = {r for r, _ in pairs}, {c for _, c in pairs}
        for r, c in pairs:
            res.tp[beh] += 1
            res.matched.append((gts[c], ps[r]))
            res.latency[beh].append(
                float(
                    (ps[r].alert_at if ps[r].alert_at is not None else ps[r].start) - gts[c].t_start
                )
            )
            res.scored.append((beh, ps[r].score, True))
        for j, g in enumerate(gts):
            if j not in mg:
                res.fn[beh] += 1
                res.missed.append(g)
        for i, p in enumerate(ps):
            if i in mp:
                continue
            if any(cost[i, j] < 1e5 for j in range(len(gts))):
                res.dup[beh] += 1  # trùng một nhãn đã khớp (cùng ghế, cùng lúc)
            elif any(min(p.end, ig.t_end) - max(p.start, ig.t_start) > 0 for ig in gt.ignore):
                continue  # nằm trong vùng không đánh giá
            else:
                res.fp[beh] += 1
                res.false_alerts.append(p)
                res.scored.append((beh, p.score, False))
    return res


def _prf(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    p = tp / (tp + fp) if tp + fp else float("nan")
    r = tp / (tp + fn) if tp + fn else float("nan")
    f = 2 * p * r / (p + r) if p == p and r == r and (p + r) > 0 else float("nan")
    return p, r, f


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (float("nan"), float("nan"))
    ph = k / n
    den = 1 + z * z / n
    c = (ph + z * z / (2 * n)) / den
    h = z * math.sqrt(ph * (1 - ph) / n + z * z / (4 * n * n)) / den
    return (max(0.0, c - h), min(1.0, c + h))


def summarize(results: list[VideoResult], boot: int = 2000, seed: int = 7) -> dict[str, Any]:
    behaviors = sorted({b for r in results for b in (*r.tp, *r.fp, *r.fn)})
    hours = sum(r.hours for r in results)
    rng = np.random.default_rng(seed)
    idx = np.arange(len(results))
    out: dict[str, Any] = {"videos": len(results), "hours": round(hours, 4), "behaviors": {}}
    for beh in [*behaviors, "ALL"]:

        def counts(sel: np.ndarray, beh: str = beh) -> tuple[int, int, int]:
            if beh == "ALL":
                return (
                    sum(sum(results[i].tp.values()) for i in sel),
                    sum(sum(results[i].fp.values()) for i in sel),
                    sum(sum(results[i].fn.values()) for i in sel),
                )
            return (
                sum(results[i].tp[beh] for i in sel),
                sum(results[i].fp[beh] for i in sel),
                sum(results[i].fn[beh] for i in sel),
            )

        tp, fp, fn = counts(idx)
        p, r, f = _prf(tp, fp, fn)
        bs = (
            np.array(
                [_prf(*counts(rng.choice(idx, size=len(idx), replace=True))) for _ in range(boot)]
            )
            if len(idx) > 1
            else np.full((1, 3), np.nan)
        )
        ci = {
            k: [
                round(float(np.nanpercentile(bs[:, j], 2.5)), 4),
                round(float(np.nanpercentile(bs[:, j], 97.5)), 4),
            ]
            if np.isfinite(bs[:, j]).any()
            else [None, None]
            for j, k in enumerate(("precision", "recall", "f1"))
        }
        lat = [
            x
            for rr in results
            for x in (
                rr.latency[beh] if beh != "ALL" else [y for v in rr.latency.values() for y in v]
            )
        ]
        out["behaviors"][beh] = {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "dup": sum((rr.dup[beh] if beh != "ALL" else sum(rr.dup.values())) for rr in results),
            "precision": None if p != p else round(p, 4),
            "recall": None if r != r else round(r, 4),
            "f1": None if f != f else round(f, 4),
            "ci95": ci,
            "recall_wilson95": [None if x != x else round(x, 4) for x in wilson(tp, tp + fn)],
            "faph": round(fp / hours, 3) if hours else None,
            "latency_s": {
                "median": round(float(np.median(lat)), 3),
                "p95": round(float(np.percentile(lat, 95)), 3),
                "n": len(lat),
            }
            if lat
            else None,
        }
    return out


def slice_recall(
    results: list[VideoResult], gts: dict[str, GroundTruth], attribute: str
) -> dict[str, dict[str, Any]]:
    """Recall theo giá trị một thuộc tính người (vd glasses, skin_tone_monk) — Wilson CI 95%."""
    acc: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for r in results:
        seat_attr = {
            s.get("seat"): s.get("attributes", {}).get(attribute) for s in gts[r.video].subjects
        }
        for g, _ in r.matched:
            if g.seat in seat_attr:
                acc[str(seat_attr[g.seat])][0] += 1
                acc[str(seat_attr[g.seat])][1] += 1
        for g in r.missed:
            if g.seat in seat_attr:
                acc[str(seat_attr[g.seat])][1] += 1
    return {
        k: {"recall": round(tp / n, 4), "n": n, "wilson95": [round(x, 4) for x in wilson(tp, n)]}
        for k, (tp, n) in sorted(acc.items())
    }
