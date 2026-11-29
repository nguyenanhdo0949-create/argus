"""Bộ kiểm chứng tổng hợp có đáp án (ARGUS-SYNTH v1).

Mục đích: kiểm chứng ĐẦU–CUỐI chính pipeline phát hành (bản `argus-edge replay`) và chính bộ đánh
giá, với đáp án biết trước tuyệt đối. Phạm vi trung thực: chỉ các hành vi tạo được bằng biến đổi ảnh
có kiểm soát — phá camera (V16: che, tắt đèn, xoay/dịch, mất nét, đóng băng hình), rời chỗ (V02) — cùng
các đoạn "gây nhầm" (người đi ngang che thoáng qua, ánh sáng dao động) để đo cảnh báo sai.
KHÔNG đo được hành vi tinh (V04, V08–V10): cần dữ liệu quay thật theo docs/data/protocol.md.

Cảnh nền: ảnh mẫu công khai `bus.jpg` (Ultralytics, nguồn COCO) cắt còn 2 người, cộng nhiễu cảm biến
mỗi khung (camera thật luôn có nhiễu — nếu không, bộ phát hiện "đóng băng hình" sẽ báo đúng là ảnh tĩnh).
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from argus_ml.labels import GroundTruth, GtEvent

FPS = 25
T0 = 1_800_000_000.0  # mốc thời gian cố định ⇒ kết quả tái lập
ROOT = Path(__file__).resolve().parents[3]
SAMPLE = ROOT / "ml" / ".venv" / "Lib" / "site-packages" / "ultralytics" / "assets" / "bus.jpg"
POSE_PT = ROOT / "models" / "_weights" / "yolo11n-pose.pt"
SEATS = {"A1": (1.0, 1.5), "A2": (2.2, 1.5), "B1": (1.0, 2.6), "B2": (2.2, 2.6)}


@dataclass
class Segment:
    effect: str  # cover | dark | shift | blur | freeze | remove_a2 | pass_by | flicker
    t_start: float
    t_end: float
    gt: str | None = None  # hành vi kỳ vọng (None = đoạn gây nhầm, KHÔNG được cảnh báo)
    seat: str | None = None


@dataclass
class Scenario:
    name: str
    duration: float
    segments: list[Segment] = field(default_factory=list)
    note: str = ""


SCENARIOS: list[Scenario] = [
    Scenario("normal", 120, [], "Phòng bình thường — chỉ nhiễu cảm biến; đo cảnh báo sai nền"),
    Scenario(
        "confusers",
        90,
        [Segment("pass_by", 20, 21.2), Segment("flicker", 40, 60), Segment("pass_by", 70, 71.0)],
        "Người đi ngang che camera < 1,5 s, ánh sáng dao động ±10%",
    ),
    Scenario(
        "lens_cover", 60, [Segment("cover", 30, 42, "V16_CAMERA_TAMPER")], "Che ống kính 12 s"
    ),
    Scenario(
        "lights_off", 60, [Segment("dark", 25, 37, "V16_CAMERA_TAMPER")], "Tắt đèn: độ sáng còn 15%"
    ),
    Scenario(
        "camera_bump",
        60,
        [Segment("shift", 30, 60, "V16_CAMERA_TAMPER")],
        "Camera bị đẩy lệch 6% khung hình và giữ nguyên",
    ),
    Scenario(
        "defocus",
        60,
        [Segment("blur", 25, 40, "V16_CAMERA_TAMPER")],
        "Mất nét/bôi bẩn ống kính 15 s",
    ),
    Scenario(
        "frozen_feed",
        60,
        [Segment("freeze", 25, 40, "V16_CAMERA_TAMPER")],
        "Luồng bị thay bằng ảnh tĩnh 15 s",
    ),
    Scenario(
        "leave_seat",
        80,
        [Segment("remove_a2", 30, 60, "V02_ABSENCE", "A2")],
        "Thí sinh ghế A2 rời chỗ 30 s không xin phép",
    ),
    Scenario(
        "short_leave",
        60,
        [Segment("remove_a2", 30, 34)],
        "Rời chỗ 4 s (dưới ân hạn) — KHÔNG được cảnh báo",
    ),
]


def body_anchor(kp: np.ndarray) -> tuple[float, float]:
    """Giống hệt argus_vision.seats.body_anchor (vai → hông 60%) để hiệu chuẩn khớp pipeline."""
    vis = kp[:, 2] >= 0.3
    ls, rs, lh, rh = kp[5], kp[6], kp[11], kp[12]
    if vis[5] and vis[6]:
        sx, sy = (ls[0] + rs[0]) / 2, (ls[1] + rs[1]) / 2
        if vis[11] and vis[12]:
            hx, hy = (lh[0] + rh[0]) / 2, (lh[1] + rh[1]) / 2
            return float(sx + 0.6 * (hx - sx)), float(sy + 0.6 * (hy - sy))
        sw = float(np.hypot(ls[0] - rs[0], ls[1] - rs[1]))
        return float(sx), float(sy + 0.9 * sw)
    raise ValueError("thiếu keypoint vai")


def scene() -> tuple[np.ndarray, list[tuple[float, float]], tuple[int, int, int, int]]:
    """Cảnh 2 người + điểm neo (để hiệu chuẩn) + hộp người thứ hai (để "rời chỗ")."""
    from ultralytics import YOLO

    base = cv2.imread(str(SAMPLE))[:, :500].copy()
    res = YOLO(str(POSE_PT)).predict(base, verbose=False, conf=0.6)[0]
    people = sorted(
        zip(res.boxes.xyxy.cpu().numpy(), res.keypoints.data.cpu().numpy(), strict=True),
        key=lambda bk: bk[0][0],
    )
    if len(people) != 2:
        raise RuntimeError(f"Cảnh nền cần đúng 2 người, thấy {len(people)}")
    anchors = [body_anchor(k) for _, k in people]
    x1, y1, x2, y2 = (int(v) for v in people[1][0])
    return base, anchors, (x1, y1, x2, y2)


def config(anchors: list[tuple[float, float]], t0: float = T0) -> dict[str, Any]:
    src = np.float32(
        [
            anchors[0],
            anchors[1],
            (anchors[0][0], anchors[0][1] + 200),
            (anchors[1][0], anchors[1][1] + 200),
        ]
    )
    dst = np.float32([SEATS["A1"], SEATS["A2"], SEATS["B1"], SEATS["B2"]])
    h = cv2.getPerspectiveTransform(src, dst)
    start = datetime.fromtimestamp(t0, UTC) - timedelta(minutes=10)
    return {
        "session_id": str(uuid.UUID(int=1)),
        "room_id": str(uuid.UUID(int=2)),
        "room_code": "SYNTH",
        "starts_at": start.isoformat(),
        "ends_at": (start + timedelta(hours=2)).isoformat(),
        "policy": {"name": "Mặc định", "mode": "HALL"},
        "seats": [
            {
                "seat_id": str(uuid.UUID(int=100 + i)),
                "label": k,
                "row": 0 if k[0] == "A" else 1,
                "col": int(k[1]) - 1,
                "x_m": x,
                "y_m": y,
                "candidate_id": str(uuid.UUID(int=200 + i)),
                "seat_assignment_id": str(uuid.UUID(int=300 + i)),
            }
            for i, (k, (x, y)) in enumerate(SEATS.items())
        ],
        "cameras": [
            {
                "camera_id": "synth-cam",
                "source": "file:synth",
                "role": "room_front",
                "homography": h.tolist(),
            }
        ],
    }


def render(
    sc: Scenario, base: np.ndarray, hide: tuple[int, int, int, int], out: Path, seed: int = 11
) -> None:
    rng = np.random.default_rng(seed)
    h, w = base.shape[:2]
    vw = cv2.VideoWriter(str(out), cv2.VideoWriter_fourcc(*"MJPG"), FPS, (w, h))
    frozen: np.ndarray | None = None
    x1, y1, x2, y2 = hide
    fill = base[y1:y2, min(w - 1, x2 + 5) : min(w, x2 + 25)].mean(axis=(0, 1))
    for i in range(int(sc.duration * FPS)):
        t = i / FPS
        active = [s for s in sc.segments if s.t_start <= t < s.t_end]
        f = base.astype(np.float32)
        for s in active:
            if s.effect == "remove_a2":
                f[y1:y2, x1:x2] = fill + rng.normal(0, 6, (y2 - y1, x2 - x1, 3))
        if any(s.effect == "shift" for s in active):
            f = np.roll(f, int(0.06 * w), axis=1)
        if any(s.effect == "flicker" for s in active):
            f *= 1.0 + 0.1 * np.sin(2 * np.pi * 0.7 * t)
        for s in active:
            if s.effect == "pass_by":
                k = (t - s.t_start) / (s.t_end - s.t_start)
                bx = int(-0.3 * w + k * 1.6 * w)
                f[:, max(0, bx) : max(0, min(w, bx + int(0.3 * w)))] *= 0.15
        f = np.clip(f + rng.integers(-3, 4, f.shape), 0, 255)
        if any(s.effect == "dark" for s in active):
            f = f * 0.15 + rng.integers(0, 3, f.shape)
        if any(s.effect == "blur" for s in active):
            f = cv2.GaussianBlur(f, (0, 0), 6)
        if any(s.effect == "cover" for s in active):
            f = rng.integers(0, 6, f.shape).astype(np.float32)
        frame = np.clip(f, 0, 255).astype(np.uint8)
        if any(s.effect == "freeze" for s in active):
            frozen = frame if frozen is None else frozen
            frame = frozen
        else:
            frozen = None
        vw.write(frame)
    vw.release()


def ground_truth(sc: Scenario) -> GroundTruth:
    subjects = [{"id": f"S{k}", "seat": k, "attributes": {}} for k in SEATS]
    events = [
        GtEvent(s.gt, s.t_start, min(s.t_end, sc.duration), s.seat) for s in sc.segments if s.gt
    ]
    return GroundTruth(
        video=f"{sc.name}.avi", duration_s=sc.duration, fps=FPS, subjects=subjects, events=events
    )


def build(out_dir: Path) -> list[tuple[Scenario, Path, Path, Path]]:
    """Sinh (video, nhãn, cấu hình ca thi) cho mọi kịch bản; bỏ qua nếu đã có (tái lập)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    base, anchors, hide = scene()
    cfg_path = out_dir / "session.json"
    cfg_path.write_text(json.dumps(config(anchors), ensure_ascii=False, indent=1), "utf-8")
    items = []
    for sc in SCENARIOS:
        video, gt_path = out_dir / f"{sc.name}.avi", out_dir / f"{sc.name}.gt.json"
        if not video.exists():
            render(sc, base, hide, video)
        ground_truth(sc).save(gt_path)
        items.append((sc, video, gt_path, cfg_path))
    return items
