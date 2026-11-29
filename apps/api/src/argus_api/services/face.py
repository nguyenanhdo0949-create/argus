"""Khuôn mặt phía Core: phát hiện YuNet + embedding SFace (OpenCV Zoo — MIT / Apache-2.0).

Dùng cho đăng ký mẫu (enrollment) và xác thực 1:1 tại kiosk check-in. Mẫu khuôn mặt KHÔNG rời
Core: Edge gửi embedding thăm dò lên để so (Phần V.2.g).

Ghi chú hướng mặt (liveness chủ động): ảnh KHÔNG lật gương. Khi thí sinh quay mặt sang TRÁI của
họ, mũi dịch về phía PHẢI của ảnh ⇒ chỉ số lệch r > 0.
"""

from __future__ import annotations

import hashlib
import math
import threading
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import numpy.typing as npt

YUNET_FILE = "face_detection_yunet_2023mar.onnx"
SFACE_FILE = "face_recognition_sface_2021dec.onnx"
MODEL_VERSION = "sface-2021dec+yunet-2023mar"
EMBEDDING_DIM = 128


class FaceError(Exception):
    pass


@dataclass(frozen=True)
class FaceAnalysis:
    embedding: npt.NDArray[np.float32]
    bbox: tuple[int, int, int, int]
    landmarks: list[tuple[float, float]]
    score: float
    face_px: int
    sharpness: float
    brightness: float
    yaw_ratio: float
    quality: float
    face_count: int

    @property
    def yaw_deg(self) -> float:
        return math.degrees(math.asin(max(-1.0, min(1.0, self.yaw_ratio * 1.6))))


class FaceEngine:
    def __init__(self, models_dir: Path) -> None:
        self._dir = models_dir
        self._lock = threading.Lock()
        self._det: cv2.FaceDetectorYN | None = None
        self._rec: cv2.FaceRecognizerSF | None = None

    @property
    def available(self) -> bool:
        return (self._dir / YUNET_FILE).exists() and (self._dir / SFACE_FILE).exists()

    def _load(self) -> tuple[cv2.FaceDetectorYN, cv2.FaceRecognizerSF]:
        if self._det is None or self._rec is None:
            if not self.available:
                raise FaceError(
                    "Chưa tải mô hình khuôn mặt — chạy: uv run python scripts/fetch_models.py"
                )
            self._det = cv2.FaceDetectorYN.create(
                str(self._dir / YUNET_FILE), "", (320, 320), 0.8, 0.3, 50
            )
            self._rec = cv2.FaceRecognizerSF.create(str(self._dir / SFACE_FILE), "")
        return self._det, self._rec

    def analyze(self, image_bgr: npt.NDArray[np.uint8]) -> FaceAnalysis:
        if image_bgr is None or image_bgr.ndim != 3:
            raise FaceError("Ảnh không hợp lệ")
        with self._lock:  # đối tượng OpenCV DNN không an toàn đa luồng
            det, rec = self._load()
            h, w = image_bgr.shape[:2]
            det.setInputSize((w, h))
            _, faces = det.detect(image_bgr)
            if faces is None or len(faces) == 0:
                raise FaceError("Không thấy khuôn mặt trong ảnh")
            face = max(faces, key=lambda f: float(f[2] * f[3]))  # khuôn mặt lớn nhất
            aligned = rec.alignCrop(image_bgr, face)
            feat = rec.feature(aligned).astype(np.float32).reshape(-1)
        norm = float(np.linalg.norm(feat)) or 1.0
        embedding = (feat / norm).astype(np.float32)
        x, y, fw, fh = (int(v) for v in face[:4])
        lms = [(float(face[4 + 2 * i]), float(face[5 + 2 * i])) for i in range(5)]
        (rex, rey), (lex, ley), (nx, _ny) = lms[0], lms[1], lms[2]
        eye_dist = max(1e-3, math.hypot(lex - rex, ley - rey))
        yaw_ratio = (nx - (rex + lex) / 2.0) / eye_dist
        x0, y0 = max(0, x), max(0, y)
        crop = cv2.cvtColor(image_bgr[y0 : y0 + fh, x0 : x0 + fw], cv2.COLOR_BGR2GRAY)
        sharp = float(cv2.Laplacian(crop, cv2.CV_64F).var()) if crop.size else 0.0
        bright = float(crop.mean()) if crop.size else 0.0
        face_px = min(fw, fh)
        quality = _quality(face_px, sharp, bright, abs(yaw_ratio), float(face[14]))
        return FaceAnalysis(
            embedding=embedding,
            bbox=(x, y, fw, fh),
            landmarks=lms,
            score=float(face[14]),
            face_px=face_px,
            sharpness=sharp,
            brightness=bright,
            yaw_ratio=float(yaw_ratio),
            quality=quality,
            face_count=len(faces),
        )


def _quality(face_px: int, sharp: float, bright: float, yaw_abs: float, det_score: float) -> float:
    """Điểm chất lượng 0..1 kết hợp kích thước, độ nét, độ sáng, góc mặt, độ tin cậy phát hiện."""
    size_q = min(1.0, max(0.0, (face_px - 60) / 100))
    sharp_q = min(1.0, sharp / 120.0)
    bright_q = 1.0 - min(1.0, abs(bright - 130.0) / 110.0)
    pose_q = max(0.0, 1.0 - yaw_abs / 0.35)
    return round(
        float(0.3 * size_q + 0.25 * sharp_q + 0.15 * bright_q + 0.2 * pose_q + 0.1 * det_score), 4
    )


def cosine(a: npt.NDArray[np.float32], b: npt.NDArray[np.float32]) -> float:
    na, nb = float(np.linalg.norm(a)), float(np.linalg.norm(b))
    if na == 0 or nb == 0:
        return 0.0
    return float(np.dot(a, b) / (na * nb))


#: Liveness chủ động "nhìn thẳng → quay TRÁI → quay PHẢI" (tỷ lệ lệch mũi so với hai mắt, ảnh không lật gương)
YAW_TURN = 0.12
YAW_CENTER = 0.10


def head_turn_problems(
    center: FaceAnalysis,
    left: FaceAnalysis,
    right: FaceAnalysis,
    raw_frames: list[bytes],
    reference: npt.NDArray[np.float32],
    threshold: float,
) -> list[str]:
    """Lý do KHÔNG đạt liveness chủ động (rỗng = đạt). Dùng chung cho kiosk điểm danh và đăng ký khuôn mặt.

    Ảnh in/ảnh trên màn hình không "quay đầu" được; ba khung phải khác nhau thật (chống phát lại ảnh tĩnh) và cùng
    danh tính với mẫu tham chiếu (biên an toàn 0,85 × ngưỡng vì mặt quay nghiêng khớp kém hơn mặt thẳng)."""
    out = []
    if abs(center.yaw_ratio) > YAW_CENTER:
        out.append("Khung 'nhìn thẳng' chưa nhìn thẳng")
    if left.yaw_ratio < YAW_TURN:
        out.append("Chưa quay mặt sang TRÁI theo hiệu lệnh")
    if right.yaw_ratio > -YAW_TURN:
        out.append("Chưa quay mặt sang PHẢI theo hiệu lệnh")
    if len({hashlib.sha256(d).hexdigest() for d in raw_frames}) < len(raw_frames):
        out.append("Các khung hình trùng nhau (nghi phát lại ảnh tĩnh)")
    for label, a in (("left", left), ("right", right)):
        if cosine(a.embedding, reference) < threshold * 0.85:
            out.append(f"Danh tính ở khung '{label}' không nhất quán")
    return out


def decode_image(data: bytes) -> npt.NDArray[np.uint8]:
    if len(data) > 8 * 1024 * 1024:
        raise FaceError("Ảnh quá lớn (tối đa 8 MB)")
    arr = np.frombuffer(data, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise FaceError("Không giải mã được ảnh (chỉ chấp nhận JPEG/PNG/WebP)")
    longest = max(img.shape[:2])
    if longest > 1280:  # chuẩn hóa kích thước để tốc độ ổn định
        scale = 1280 / longest
        img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return img.astype(np.uint8)


def thumbnail_jpeg(
    image: npt.NDArray[np.uint8], bbox: tuple[int, int, int, int], size: int = 112
) -> bytes:
    x, y, w, h = bbox
    pad = int(max(w, h) * 0.25)
    crop = image[max(0, y - pad) : y + h + pad, max(0, x - pad) : x + w + pad]
    if crop.size == 0:
        crop = image
    thumb = cv2.resize(crop, (size, size), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", thumb, [cv2.IMWRITE_JPEG_QUALITY, 80])
    return bytes(buf) if ok else b""
