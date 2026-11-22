"""Nạp bộ mô hình theo manifest (SHA-256 + phiên bản ghi vào từng sự kiện để truy vết)."""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path

from argus_vision.identity import FaceEncoder
from argus_vision.pipeline import Models
from argus_vision.yolo import YoloDetector, YoloPose

log = logging.getLogger(__name__)
POSE, DETECT, ROI = "yolo11n-pose.onnx", "yolo11n.onnx", "yolo11s-roi320.onnx"
FACE_TASK = "face_landmarker.task"


def _short_hash(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:12]


def load_models(models_dir: Path, provider: str = "auto", *, facemesh: bool = True, identity: bool = True, frame_detector: bool = True) -> Models:
    manifest_path = models_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text("utf-8")) if manifest_path.exists() else {}
    versions: dict[str, str] = {}

    def ver(name: str, file: str) -> str:
        m = manifest.get(name)
        return f"{name}@{m['sha256'][:12]}" if m else f"{name}@{_short_hash(models_dir / file)}"

    pose = YoloPose(models_dir / POSE, prefer=provider)
    versions["pose"] = ver("yolo11n-pose", POSE)
    roi = None
    if (models_dir / ROI).exists():
        roi = YoloDetector(models_dir / ROI, prefer=provider, conf=0.25)
        versions["roi_detector"] = ver("yolo11s-roi320", ROI)
    det = None
    if frame_detector and (models_dir / DETECT).exists():
        det = YoloDetector(models_dir / DETECT, prefer=provider, conf=0.25)
        versions["detector"] = ver("yolo11n", DETECT)
    mesh = None
    if facemesh and (models_dir / FACE_TASK).exists():
        try:
            from argus_vision.facemesh import FaceMesh

            mesh = FaceMesh(models_dir / FACE_TASK)
            versions["facemesh"] = f"face_landmarker@{_short_hash(models_dir / FACE_TASK)}"
        except Exception as exc:  # MediaPipe lỗi không được làm sập Edge — chạy suy giảm
            log.warning("Bỏ qua FaceMesh: %s", exc)
    enc = None
    if identity:
        try:
            enc = FaceEncoder(models_dir)
            versions["face"] = "sface-2021dec+yunet-2023mar"
        except FileNotFoundError as exc:
            log.warning("Bỏ qua thăm dò danh tính: %s", exc)
    return Models(pose=pose, roi_detector=roi, frame_detector=det, facemesh=mesh, face_encoder=enc, versions=versions)
