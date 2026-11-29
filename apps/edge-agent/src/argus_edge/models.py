"""Nạp bộ mô hình theo manifest (SHA-256 + phiên bản ghi vào từng sự kiện để truy vết)."""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path

from argus_vision.identity import FaceEncoder
from argus_vision.pipeline import Models
from argus_vision.runtime import choose_providers
from argus_vision.yolo import YoloDetector, YoloPose

log = logging.getLogger(__name__)
POSE, DETECT, ROI = "yolo11n-pose.onnx", "yolo11n.onnx", "yolo11s-roi320.onnx"
FACE_TASK = "face_landmarker.task"
GPU_PROVIDERS = {"CUDAExecutionProvider", "DmlExecutionProvider", "TensorrtExecutionProvider"}
PRECISIONS = ("fp32", "fp16", "int8")


def resolve_precision(models_dir: Path, provider: str, precision: str = "auto") -> str:
    """Độ chính xác của bộ YOLO (P6.3, docs/evaluation/performance.md).

    auto: GPU ⇒ FP16 (cùng độ chính xác với FP32 trên coco128, nhanh hơn và nửa bộ nhớ); CPU ⇒ FP32.
    INT8 nhanh hơn ~30% trên CPU nhưng giảm mAP 1–3 điểm ⇒ chỉ dùng khi chọn rõ (máy chỉ có CPU, đã thẩm định).
    Thiếu thư mục biến thể ⇒ quay về FP32 (cảnh báo), không dừng Edge.
    """
    if precision == "auto":
        precision = "fp16" if choose_providers(provider)[0] in GPU_PROVIDERS else "fp32"
    if precision not in PRECISIONS:
        raise ValueError(
            f"Độ chính xác không hợp lệ: {precision} (chọn {', '.join(PRECISIONS)} hoặc auto)"
        )
    if precision != "fp32" and not (models_dir / precision / POSE).exists():
        log.warning(
            "Chưa có mô hình %s tại %s — dùng FP32 (sinh bằng: argus-ml optimize build)",
            precision,
            models_dir / precision,
        )
        return "fp32"
    return precision


def _short_hash(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:12]


def load_models(
    models_dir: Path,
    provider: str = "auto",
    *,
    facemesh: bool = True,
    identity: bool = True,
    frame_detector: bool = True,
    precision: str = "auto",
) -> Models:
    precision = resolve_precision(models_dir, provider, precision)
    yolo_dir = models_dir if precision == "fp32" else models_dir / precision
    manifest_path = yolo_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text("utf-8")) if manifest_path.exists() else {}
    versions: dict[str, str] = {}

    def ver(name: str, file: str) -> str:
        # Phiên bản ghi vào từng sự kiện: tên + độ chính xác + băm tệp thực chạy ⇒ truy vết được
        m = manifest.get(name)
        tag = name if precision == "fp32" else f"{name}+{precision}"
        return f"{tag}@{m['sha256'][:12]}" if m else f"{tag}@{_short_hash(yolo_dir / file)}"

    pose = YoloPose(yolo_dir / POSE, prefer=provider)
    versions["pose"] = ver("yolo11n-pose", POSE)
    roi = None
    if (yolo_dir / ROI).exists():
        roi = YoloDetector(yolo_dir / ROI, prefer=provider, conf=0.25)
        versions["roi_detector"] = ver("yolo11s-roi320", ROI)
    det = None
    if frame_detector and (yolo_dir / DETECT).exists():
        det = YoloDetector(yolo_dir / DETECT, prefer=provider, conf=0.25)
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
    return Models(
        pose=pose,
        roi_detector=roi,
        frame_detector=det,
        facemesh=mesh,
        face_encoder=enc,
        versions=versions,
    )
