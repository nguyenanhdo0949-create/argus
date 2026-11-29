"""Nhãn chuẩn `argus.gt.v1`: khoảng thời gian hành vi theo ghế, vùng bỏ qua, thuộc tính người.

Nhập từ Label Studio (TimelineLabels) hoặc CSV; kiểm tra hợp lệ; gộp các nhãn cùng hành vi/ghế cách
nhau < 2 s theo hướng dẫn gán nhãn (docs/data/labeling-guide.md).
"""

from __future__ import annotations

import csv
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

SCHEMA = "argus.gt.v1"
BEHAVIORS = {
    "V01_IDENTITY_MISMATCH",
    "V02_ABSENCE",
    "V03_EXTRA_PERSON",
    "V04_PHONE_USE",
    "V05_WEARABLE",
    "V06_EARPIECE",
    "V07_NOTES",
    "V08_LOOKING_AT_NEIGHBOR",
    "V09_TALKING",
    "V10_PASSING_OBJECT",
    "V11_SIGNALING",
    "V12_PHOTO_OF_EXAM",
    "V13_DIGITAL_VIOLATION",
    "V14_KEYSTROKE_ANOMALY",
    "V15_SECOND_VOICE",
    "V16_CAMERA_TAMPER",
    "V17_COLLUSION",
    "V18_RF_ANOMALY",
}
MERGE_GAP_S = 2.0
MIN_DURATION_S = {"V10_PASSING_OBJECT": 0.3}
DEFAULT_MIN_DURATION_S = 0.5


@dataclass
class GtEvent:
    behavior: str
    t_start: float
    t_end: float
    seat: str | None = None
    difficulty: str = "normal"
    annotator: str | None = None

    @property
    def duration(self) -> float:
        return self.t_end - self.t_start


@dataclass
class IgnoreRegion:
    t_start: float
    t_end: float
    reason: str = ""


@dataclass
class GroundTruth:
    video: str
    duration_s: float
    fps: float = 25.0
    subjects: list[dict[str, Any]] = field(default_factory=list)
    events: list[GtEvent] = field(default_factory=list)
    ignore: list[IgnoreRegion] = field(default_factory=list)
    schema: str = SCHEMA

    # ── vào/ra ────────────────────────────────────────────────────
    @classmethod
    def load(cls, path: Path | str) -> GroundTruth:
        d = json.loads(Path(path).read_text("utf-8"))
        if d.get("schema") != SCHEMA:
            raise ValueError(f"{path}: schema phải là {SCHEMA}")
        gt = cls(
            video=d["video"],
            duration_s=float(d["duration_s"]),
            fps=float(d.get("fps", 25.0)),
            subjects=list(d.get("subjects", [])),
            events=[GtEvent(**e) for e in d.get("events", [])],
            ignore=[IgnoreRegion(**i) for i in d.get("ignore", [])],
        )
        gt.validate()
        return gt

    def save(self, path: Path | str) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(
            json.dumps(asdict(self), ensure_ascii=False, indent=1) + "\n", "utf-8"
        )

    def validate(self) -> None:
        seats = {s.get("seat") for s in self.subjects if s.get("seat")}
        for i, e in enumerate(self.events):
            if e.behavior not in BEHAVIORS:
                raise ValueError(f"{self.video}: sự kiện #{i} có hành vi lạ {e.behavior}")
            if not (0 <= e.t_start < e.t_end <= self.duration_s + 1e-6):
                raise ValueError(
                    f"{self.video}: sự kiện #{i} có thời gian không hợp lệ [{e.t_start}, {e.t_end}]"
                )
            if seats and e.seat and e.seat not in seats:
                raise ValueError(
                    f"{self.video}: sự kiện #{i} gắn ghế {e.seat} không có trong danh sách người tham gia"
                )
            if e.behavior == "V16_CAMERA_TAMPER" and e.seat:
                raise ValueError(f"{self.video}: V16 là hành vi cấp phòng, không gắn ghế")

    # ── chuẩn hóa ─────────────────────────────────────────────────
    def normalized(self) -> GroundTruth:
        """Gộp nhãn cùng (hành vi, ghế) cách nhau < 2 s; bỏ nhãn quá ngắn."""
        out: list[GtEvent] = []
        for key in sorted({(e.behavior, e.seat or "") for e in self.events}):
            evs = sorted(
                (e for e in self.events if (e.behavior, e.seat or "") == key),
                key=lambda e: e.t_start,
            )
            cur: GtEvent | None = None
            for e in evs:
                if cur and e.t_start - cur.t_end < MERGE_GAP_S:
                    cur.t_end = max(cur.t_end, e.t_end)
                    cur.difficulty = (
                        "hard" if "hard" in (cur.difficulty, e.difficulty) else cur.difficulty
                    )
                else:
                    if cur:
                        out.append(cur)
                    cur = GtEvent(**asdict(e))
            if cur:
                out.append(cur)
        out = [
            e for e in out if e.duration >= MIN_DURATION_S.get(e.behavior, DEFAULT_MIN_DURATION_S)
        ]
        return GroundTruth(
            self.video,
            self.duration_s,
            self.fps,
            self.subjects,
            sorted(out, key=lambda e: e.t_start),
            self.ignore,
        )


def import_csv(
    path: Path | str, durations: dict[str, float] | None = None
) -> dict[str, GroundTruth]:
    """CSV: video,behavior,seat,start_s,end_s[,difficulty,annotator] — dành cho gán nhãn đơn giản."""
    by: dict[str, GroundTruth] = {}
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            v = row["video"].strip()
            gt = by.setdefault(v, GroundTruth(video=v, duration_s=(durations or {}).get(v, 0.0)))
            ev = GtEvent(
                behavior=row["behavior"].strip(),
                t_start=float(row["start_s"]),
                t_end=float(row["end_s"]),
                seat=(row.get("seat") or "").strip() or None,
                difficulty=(row.get("difficulty") or "normal").strip() or "normal",
                annotator=(row.get("annotator") or "").strip() or None,
            )
            gt.events.append(ev)
            gt.duration_s = max(gt.duration_s, ev.t_end)
    return by


def import_label_studio(
    path: Path | str, fps: float = 25.0, durations: dict[str, float] | None = None
) -> dict[str, GroundTruth]:
    """Xuất JSON của Label Studio (TimelineLabels, khung bắt đầu từ 1) → argus.gt.v1 theo video."""
    tasks = json.loads(Path(path).read_text("utf-8"))
    out: dict[str, GroundTruth] = {}
    for task in tasks:
        video = Path(str(task["data"].get("video", ""))).name
        gt = out.setdefault(
            video, GroundTruth(video=video, duration_s=(durations or {}).get(video, 0.0), fps=fps)
        )
        for ann in task.get("annotations", []):
            annotator = str(ann.get("completed_by", "")) or None
            regions: dict[str, dict[str, Any]] = {}
            for r in ann.get("result", []):
                rid = r.get("id")
                reg = regions.setdefault(rid, {})
                v = r.get("value", {})
                if r.get("type") == "timelinelabels":
                    reg["labels"] = v.get("timelinelabels", [])
                    reg["ranges"] = v.get("ranges", [])
                elif r.get("type") == "textarea":
                    reg["seat"] = (v.get("text") or [""])[0].strip().upper() or None
                elif r.get("type") == "choices":
                    reg["difficulty"] = (v.get("choices") or ["normal"])[0]
            for reg in regions.values():
                for label in reg.get("labels", []):
                    for rg in reg.get("ranges", []):
                        t0 = (float(rg["start"]) - 1) / fps
                        t1 = float(rg["end"]) / fps
                        if label == "IGNORE":
                            gt.ignore.append(IgnoreRegion(t0, t1, "gán nhãn: không đánh giá được"))
                        else:
                            gt.events.append(
                                GtEvent(
                                    label,
                                    t0,
                                    t1,
                                    reg.get("seat"),
                                    reg.get("difficulty", "normal"),
                                    annotator,
                                )
                            )
                        gt.duration_s = max(gt.duration_s, t1)
    return out
