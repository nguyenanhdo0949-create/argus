"""Phát lại ngoại tuyến một video qua TOÀN BỘ pipeline (không cần Core) — tái lập được.

Dùng cho: demo, gỡ lỗi, và bộ đánh giá P4 (so sự kiện với nhãn chuẩn để tính P/R/F1, FAPH).
Đầu ra: danh sách DetectionEvent (JSONL, đúng hợp đồng gửi Core) + video chú thích (tùy chọn).
"""

from __future__ import annotations

import json
import time
import uuid
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import cv2
import imageio_ffmpeg
import numpy as np
from argus_contracts import (
    CameraConfig,
    DetectionEvent,
    EdgeSessionConfig,
    ExamMode,
    default_policy,
)
from argus_vision.pipeline import CameraObservation, CameraPipeline, Models, RoomAnalyzer

from argus_edge.camera import FileSource
from argus_edge.events import to_event

COLORS = {"ok": (90, 220, 120), "flag": (40, 60, 255), "free": (200, 200, 200)}


def default_config(
    t0: float, role: str = "room_front", mode: ExamMode = ExamMode.HALL
) -> EdgeSessionConfig:
    start = datetime.fromtimestamp(t0, UTC) - timedelta(minutes=10)
    return EdgeSessionConfig(
        session_id=uuid.uuid4(),
        room_id=uuid.uuid4(),
        room_code="REPLAY",
        starts_at=start,
        ends_at=start + timedelta(hours=4),
        policy=default_policy(mode),
        seats=[],
        cameras=[CameraConfig(camera_id="replay-cam", source="file:replay", role=role)],
    )


@dataclass
class ReplayReport:
    frames: int = 0
    video_seconds: float = 0.0
    wall_seconds: float = 0.0
    events: list[DetectionEvent] = field(default_factory=list)
    timings_ms: dict[str, float] = field(default_factory=dict)

    @property
    def by_behavior(self) -> dict[str, int]:
        return dict(Counter(e.behavior.value for e in self.events if e.state.value == "ACTIVE"))

    @property
    def proc_fps(self) -> float:
        return self.frames / self.wall_seconds if self.wall_seconds else 0.0


def draw(frame: np.ndarray, obs: CameraObservation, banners: list[str]) -> np.ndarray:
    out = frame.copy()
    for o in obs.overlay:
        x1, y1, x2, y2 = o["box"]
        color = COLORS["flag"] if o["flags"] else (COLORS["ok"] if o["seat"] else COLORS["free"])
        cv2.rectangle(out, (x1, y1), (x2, y2), color, 2)
        label = f"{o['seat'] or 'T' + str(o['track'])}"
        if o.get("yaw") is not None:
            label += f" {o['yaw']:+.0f}deg"
        if o["flags"]:
            label += " " + ",".join(o["flags"])
        cv2.putText(
            out,
            label,
            (x1 + 2, max(14, y1 - 6)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            color,
            2,
            cv2.LINE_AA,
        )
    hud = f"{datetime.fromtimestamp(obs.ts, UTC):%H:%M:%S}  people={obs.persons}  cam={obs.health.status}  {obs.timings_ms.get('total', 0):.0f} ms"
    cv2.putText(out, hud, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2, cv2.LINE_AA)
    for i, b in enumerate(banners[-4:]):
        cv2.putText(
            out, b, (10, 52 + 24 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (60, 200, 255), 2, cv2.LINE_AA
        )
    return out


def replay(
    video: Path,
    models: Models,
    *,
    config: EdgeSessionConfig | None = None,
    fps: float = 8.0,
    out_video: Path | None = None,
    out_jsonl: Path | None = None,
    t0: float | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> ReplayReport:
    t0 = t0 if t0 is not None else time.time()
    cfg = config or default_config(t0)
    cam = cfg.cameras[0]
    src0 = FileSource(video, t0)
    src = FileSource(video, t0, every_n=max(1, round(src0.fps / fps)))
    pipe = CameraPipeline(cam, cfg, models)
    room = RoomAnalyzer(cfg)
    report = ReplayReport()
    sums: defaultdict[str, float] = defaultdict(float)
    writer = None
    banners: list[str] = []
    seq = 0
    started = time.perf_counter()
    last_ts = t0
    try:
        for frame, ts in src:
            obs = pipe.process(frame, ts, set())
            for em in room.observe(obs):
                em.features["emitted_at_s"] = round(
                    ts - t0, 3
                )  # thời điểm cảnh báo thật (cho đo độ trễ)
                seq += 1
                ev = to_event(
                    em,
                    edge_node="replay",
                    seq=seq,
                    session_id=cfg.session_id,
                    room_id=cfg.room_id,
                    model_versions=models.versions,
                )
                report.events.append(ev)
                if em.state.value == "ACTIVE":
                    who = (
                        em.seat_label
                        or em.features.get("virtual_seat")
                        or em.features.get("camera_id", "")
                    )
                    banners.append(
                        f"{ts - t0:6.1f}s {em.behavior.value} {who} p={em.p_candidate or 0:.2f}"
                    )
            for k, v in obs.timings_ms.items():
                sums[k] += v
            report.frames += 1
            last_ts = ts
            if out_video is not None:
                img = draw(frame, obs, banners)
                if writer is None:
                    h, w = img.shape[:2]
                    writer = imageio_ffmpeg.write_frames(
                        str(out_video),
                        (w - w % 2, h - h % 2),
                        fps=src.fps / src.every_n,
                        codec="libx264",
                        pix_fmt_in="rgb24",
                        pix_fmt_out="yuv420p",
                        macro_block_size=1,
                        ffmpeg_log_level="error",
                    )
                    writer.send(None)
                h2, w2 = img.shape[0] - img.shape[0] % 2, img.shape[1] - img.shape[1] % 2
                writer.send(np.ascontiguousarray(cv2.cvtColor(img[:h2, :w2], cv2.COLOR_BGR2RGB)))
            if progress and report.frames % 25 == 0:
                progress(report.frames, src.frames // src.every_n)
    finally:
        if writer is not None:
            writer.close()
    for em in room.close(last_ts):
        em.features["emitted_at_s"] = round(last_ts - t0, 3)
        seq += 1
        report.events.append(
            to_event(
                em,
                edge_node="replay",
                seq=seq,
                session_id=cfg.session_id,
                room_id=cfg.room_id,
                model_versions=models.versions,
            )
        )
    report.wall_seconds = time.perf_counter() - started
    report.video_seconds = last_ts - t0
    report.timings_ms = {k: round(v / max(1, report.frames), 2) for k, v in sums.items()}
    if out_jsonl is not None:
        with out_jsonl.open("w", encoding="utf-8") as f:
            for ev in report.events:
                f.write(
                    json.dumps(ev.model_dump(mode="json", by_alias=True), ensure_ascii=False) + "\n"
                )
    return report
