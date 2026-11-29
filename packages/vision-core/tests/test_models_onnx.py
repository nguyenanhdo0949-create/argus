"""Kiểm thử tích hợp với mô hình ONNX thật (bỏ qua nếu chưa xuất mô hình / thiếu ảnh mẫu)."""

from pathlib import Path

import cv2
import numpy as np
import pytest
from argus_vision.headpose import head_pose_from_keypoints
from argus_vision.identity import FaceEncoder, head_box
from argus_vision.runtime import active_provider
from argus_vision.yolo import YoloDetector, YoloPose

ROOT = Path(__file__).resolve().parents[3]
MODELS = ROOT / "models"
ASSETS = ROOT / "ml" / ".venv" / "Lib" / "site-packages" / "ultralytics" / "assets"
need = pytest.mark.skipif(
    not (MODELS / "yolo11n-pose.onnx").exists() or not (ASSETS / "bus.jpg").exists(),
    reason="Chưa có mô hình ONNX hoặc ảnh mẫu (chạy scripts/export_yolo.py với môi trường ml)",
)


@pytest.fixture(scope="module")
def pose() -> YoloPose:
    return YoloPose(MODELS / "yolo11n-pose.onnx")


@need
def test_pose_finds_people_with_plausible_keypoints(pose: YoloPose) -> None:
    img = cv2.imread(str(ASSETS / "bus.jpg"))
    people = pose(img)
    assert len(people) >= 3
    for p in people:
        vis = p.keypoints[p.keypoints[:, 2] > 0.5]
        assert len(vis) == 0 or (
            (vis[:, 0] >= p.box.x1 - 20).all() and (vis[:, 0] <= p.box.x2 + 20).all()
        )
    assert active_provider(pose.session) in (
        "DmlExecutionProvider",
        "CUDAExecutionProvider",
        "CPUExecutionProvider",
    )


@need
def test_detector_finds_bus_and_people() -> None:
    det = YoloDetector(MODELS / "yolo11n.onnx")
    labels = [d.label for d in det(cv2.imread(str(ASSETS / "bus.jpg")))]
    assert "bus" in labels and labels.count("person") >= 3


@need
def test_roi_detector_runs_on_crops() -> None:
    det = YoloDetector(MODELS / "yolo11s-roi320.onnx")
    assert det.size == 320
    img = cv2.imread(str(ASSETS / "bus.jpg"))
    out = det(img[200:700, 0:400])
    assert any(d.label == "person" for d in out)


@need
def test_head_pose_and_face_probe_on_real_faces(pose: YoloPose) -> None:
    img = cv2.imread(str(ASSETS / "zidane.jpg"))
    people = sorted(pose(img), key=lambda p: -p.box.area)[:2]
    assert len(people) == 2
    poses = [head_pose_from_keypoints(p) for p in people]
    assert all(hp is not None and hp.frontal and abs(hp.yaw) < 60 for hp in poses)
    if not (MODELS / "face_recognition_sface_2021dec.onnx").exists():
        pytest.skip("thiếu mô hình khuôn mặt")
    enc = FaceEncoder(MODELS, min_face_px=24)
    h, w = img.shape[:2]
    probes = []
    for p in people:
        hb = head_box(p, w, h)
        assert hb is not None
        probe = enc.encode(img[int(hb.y1) : int(hb.y2), int(hb.x1) : int(hb.x2)])
        if probe is not None:
            probes.append(probe)
    assert probes, "không tạo được embedding nào"
    for pr in probes:
        assert pr.embedding.shape == (128,) and abs(float(np.linalg.norm(pr.embedding)) - 1) < 1e-4
    if len(probes) == 2:  # hai người khác nhau ⇒ cosine thấp hơn ngưỡng SFace
        assert float(probes[0].embedding @ probes[1].embedding) < 0.363
