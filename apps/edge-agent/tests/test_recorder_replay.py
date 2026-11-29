import hashlib
from pathlib import Path

import cv2
import numpy as np
import pytest
from argus_edge.recorder import RingBuffer, write_clip, write_still

ROOT = Path(__file__).resolve().parents[3]
MODELS = ROOT / "models"
SAMPLE = ROOT / "ml" / ".venv" / "Lib" / "site-packages" / "ultralytics" / "assets" / "zidane.jpg"


def test_ring_buffer_retention_and_window() -> None:
    rb = RingBuffer(width=320, fps=10, retain_s=2.0)
    img = np.zeros((480, 640, 3), np.uint8)
    for i in range(50):
        rb.push(img, 100 + i * 0.1)
    span = rb.span
    assert span is not None and span[1] - span[0] <= 2.0 + 1e-6
    assert len(rb.window(104.0, 104.5)) == 6 and rb.scale == 0.5


def test_clip_is_valid_h264_and_hash_matches(tmp_path: Path) -> None:
    rb = RingBuffer(width=320, fps=8, retain_s=10)
    rng = np.random.default_rng(1)
    for i in range(40):
        rb.push((rng.random((240, 320, 3)) * 255).astype(np.uint8), 1000 + i / 8)
    frames = rb.window(1000, 1005)
    clip = write_clip(frames, tmp_path, "T101 · A1 · V04", (10, 10, 100, 100), 1.0, 8.0)
    assert clip is not None and clip.mime == "video/mp4" and clip.frames == len(frames)
    assert hashlib.sha256(clip.path.read_bytes()).hexdigest() == clip.sha256
    cap = cv2.VideoCapture(str(clip.path))
    n = 0
    while cap.read()[0]:
        n += 1
    assert n == len(frames)
    still = write_still(frames[3], tmp_path, "x", None, 1.0)
    assert still is not None and cv2.imread(str(still.path)) is not None
    # Vùng chủ thể chuẩn hóa theo khung của tệp (320×240) — Core dùng khi xuất bản làm mờ
    assert clip.subject_box == (0.0312, 0.0417, 0.3125, 0.4167) and still.subject_box is None


@pytest.mark.skipif(
    not (MODELS / "yolo11n-pose.onnx").exists() or not SAMPLE.exists(),
    reason="thiếu mô hình/ảnh mẫu",
)
def test_replay_end_to_end_detects_lens_cover_only(tmp_path: Path) -> None:
    """Video tổng hợp 20 s: 12 s cảnh bình thường (có nhiễu cảm biến) rồi bị che ống kính."""
    from argus_edge.models import load_models
    from argus_edge.replay import replay

    base = cv2.imread(str(SAMPLE))
    h, w = base.shape[:2]
    video = tmp_path / "scene.avi"
    vw = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"MJPG"), 8.0, (w, h))
    rng = np.random.default_rng(3)
    for i in range(160):
        if i < 96:
            f = np.clip(base.astype(np.int16) + rng.integers(-4, 5, base.shape), 0, 255).astype(
                np.uint8
            )
        else:
            f = rng.integers(0, 6, base.shape).astype(np.uint8)
        vw.write(f)
    vw.release()
    models = load_models(MODELS, "auto", facemesh=False, identity=False)
    out = tmp_path / "annotated.mp4"
    t0 = 1_800_000_000.0
    rep = replay(video, models, fps=8, out_video=out, out_jsonl=tmp_path / "ev.jsonl", t0=t0)
    active = rep.by_behavior
    assert active.get("V16_CAMERA_TAMPER", 0) == 1, active
    assert set(active) == {"V16_CAMERA_TAMPER"}, active  # không báo giả hành vi nào khác
    v16 = next(
        e
        for e in rep.events
        if e.behavior.value == "V16_CAMERA_TAMPER" and e.state.value == "ACTIVE"
    )
    assert 12.0 <= v16.ts_start.timestamp() - t0 <= 15.0
    assert v16.seat_id is None and v16.features["camera_id"] == "replay-cam"
    assert out.exists() and out.stat().st_size > 10_000
    assert (tmp_path / "ev.jsonl").read_text("utf-8").count("\n") == len(rep.events)
