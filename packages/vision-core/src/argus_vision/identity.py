"""Thăm dò danh tính tại chỗ ngồi (V01) — YuNet + SFace (OpenCV Zoo, MIT/Apache-2.0).

Embedding tạo theo ĐÚNG quy trình của Core (alignCrop 5 điểm → SFace → chuẩn hóa L2) để so được
với mẫu đã đăng ký. Mẫu KHÔNG bao giờ xuống Edge: Edge chỉ gửi embedding thăm dò lên Core (1:1).

An toàn chống báo giả cho hành vi CRITICAL:
- chỉ thăm dò khi mặt gốc ≥ `min_face_px` (mức IDENTIFY của DORI) — phóng to ảnh không thêm thông tin;
- điểm chất lượng tính trên kích thước GỐC; Core bỏ qua lần so có chất lượng < 0.35;
- V01 chỉ phát khi ≥ 2 lần liên tiếp KHÔNG khớp với biên an toàn (xem `IdentityTracker`).
"""

from __future__ import annotations

import math
import threading
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import numpy.typing as npt

from argus_vision.types import L_EAR, L_EYE, NOSE, R_EAR, R_EYE, Box, Person

YUNET_FILE = "face_detection_yunet_2023mar.onnx"
SFACE_FILE = "face_recognition_sface_2021dec.onnx"


@dataclass(slots=True)
class FaceProbe:
    embedding: npt.NDArray[np.float32]
    quality: float
    face_px: int
    det_score: float
    yaw_ratio: float


def head_box(p: Person, frame_w: int, frame_h: int) -> Box | None:
    pts = [q for q in (p.kp(i, 0.3) for i in (NOSE, L_EYE, R_EYE, L_EAR, R_EAR)) if q is not None]
    if len(pts) < 2:
        return None
    xs, ys = [q[0] for q in pts], [q[1] for q in pts]
    span = max(max(xs) - min(xs), max(ys) - min(ys), 8.0)
    side = span * 2.4
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    return Box(
        max(0.0, cx - side / 2),
        max(0.0, cy - side * 0.55),
        min(frame_w - 1.0, cx + side / 2),
        min(frame_h - 1.0, cy + side * 0.45),
    )


class FaceEncoder:
    def __init__(self, models_dir: Path | str, min_face_px: int = 48) -> None:
        d = Path(models_dir)
        for f in (YUNET_FILE, SFACE_FILE):
            if not (d / f).exists():
                raise FileNotFoundError(f"Không thấy {d / f} — chạy scripts/fetch_models.py")
        self._det = cv2.FaceDetectorYN.create(str(d / YUNET_FILE), "", (160, 160), 0.7, 0.3, 5)
        self._rec = cv2.FaceRecognizerSF.create(str(d / SFACE_FILE), "")
        self._lock = threading.Lock()
        self.min_face_px = min_face_px

    def encode(self, crop_bgr: npt.NDArray[np.uint8]) -> FaceProbe | None:
        h, w = crop_bgr.shape[:2]
        if min(h, w) < 16:
            return None
        scale = max(1.0, 160.0 / min(h, w))
        img = (
            cv2.resize(crop_bgr, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
            if scale > 1
            else crop_bgr
        )
        with self._lock:
            self._det.setInputSize((img.shape[1], img.shape[0]))
            _, faces = self._det.detect(img)
            if faces is None or len(faces) == 0:
                return None
            face = max(faces, key=lambda f: float(f[2] * f[3]))
            face_px = int(min(face[2], face[3]) / scale)
            if face_px < self.min_face_px:
                return None
            feat = self._rec.feature(self._rec.alignCrop(img, face)).astype(np.float32).reshape(-1)
        emb = feat / (float(np.linalg.norm(feat)) or 1.0)
        lms = [(float(face[4 + 2 * i]), float(face[5 + 2 * i])) for i in range(5)]
        (rex, rey), (lex, ley), (nx, _ny) = lms[0], lms[1], lms[2]
        eye = max(1e-3, math.hypot(lex - rex, ley - rey))
        yaw_ratio = (nx - (rex + lex) / 2) / eye
        x, y, fw, fh = (int(v) for v in face[:4])
        roi = cv2.cvtColor(img[max(0, y) : y + fh, max(0, x) : x + fw], cv2.COLOR_BGR2GRAY)
        sharp = float(cv2.Laplacian(roi, cv2.CV_64F).var()) / (scale * scale) if roi.size else 0.0
        bright = float(roi.mean()) if roi.size else 0.0
        size_q = min(1.0, max(0.0, (face_px - 32) / 64))
        sharp_q = min(1.0, sharp / 60.0)
        bright_q = 1.0 - min(1.0, abs(bright - 130.0) / 110.0)
        pose_q = max(0.0, 1.0 - abs(yaw_ratio) / 0.35)
        quality = (
            0.3 * size_q + 0.25 * sharp_q + 0.15 * bright_q + 0.2 * pose_q + 0.1 * float(face[14])
        )
        return FaceProbe(
            emb.astype(np.float32),
            round(float(quality), 4),
            face_px,
            float(face[14]),
            float(yaw_ratio),
        )


class IdentityTracker:
    """Trạng thái xác thực một ghế: lịch thăm dò + chuỗi không khớp liên tiếp."""

    def __init__(
        self,
        interval_s: float = 600.0,
        retry_s: float = 20.0,
        needed: int = 2,
        margin: float = 0.05,
    ) -> None:
        self.interval_s, self.retry_s, self.needed, self.margin = (
            interval_s,
            retry_s,
            needed,
            margin,
        )
        self.next_due = 0.0
        self.streak = 0
        self.verified_at: float | None = None
        self.last_score: float | None = None

    def due(self, ts: float) -> bool:
        return ts >= self.next_due

    def force(self) -> None:
        """Bắt buộc thăm dò lại ngay (vd sau khi thí sinh rời phòng có phép quay lại)."""
        self.next_due = 0.0
        self.verified_at = None

    def record(
        self, ts: float, match: bool | None, score: float | None, threshold: float
    ) -> float | None:
        """Ghi kết quả từ Core; trả điểm tín hiệu V01 (1.0 = chắc chắn sai người) hoặc None."""
        self.last_score = score
        if match is None or score is None:
            self.next_due = ts + self.retry_s
            return None
        if match:
            self.streak, self.verified_at = 0, ts
            self.next_due = ts + self.interval_s
            return 0.0
        if score < threshold - self.margin:
            self.streak += 1
        self.next_due = ts + self.retry_s
        return 1.0 if self.streak >= self.needed else None
