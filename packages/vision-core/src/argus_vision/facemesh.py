"""Phân tích khuôn mặt chi tiết bằng MediaPipe FaceLandmarker (Apache-2.0) — tùy chọn.

Chỉ chạy trên ảnh cắt vùng đầu đủ lớn (≥ ~80 px), theo lịch ưu tiên (desk-cam, ghế gần camera).
Đầu ra theo cùng quy ước dấu với `headpose` (hệ tọa độ ảnh): yaw > 0 quay về phía phải ảnh,
pitch < 0 cúi xuống. Hướng đầu tính hình học từ 478 điểm 3D: vector từ trung điểm hai má (234, 454)
tới đỉnh mũi (1) — không phụ thuộc quy ước ma trận Euler.

Dùng thêm blendshape:
- jawOpen → hoạt động miệng (V09 trao đổi) qua độ dao động theo thời gian;
- eyeLook* → lệch ánh mắt ngang (cộng vào yaw hiệu dụng khi liếc mắt mà không quay đầu).
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
import numpy.typing as npt

from argus_vision.headpose import HeadPose

NOSE_TIP, CHEEK_R_IMG_LEFT, CHEEK_L_IMG_RIGHT, UPPER_LIP, LOWER_LIP, FOREHEAD, CHIN = (
    1,
    234,
    454,
    13,
    14,
    10,
    152,
)
GAZE_GAIN_DEG = 25.0


@dataclass(slots=True)
class FaceMeshResult:
    pose: HeadPose
    jaw_open: float
    mouth_ratio: float
    gaze_x: float
    blendshapes: dict[str, float] = field(default_factory=dict)

    @property
    def effective_yaw(self) -> float:
        return self.pose.yaw + GAZE_GAIN_DEG * self.gaze_x


class FaceMesh:
    def __init__(self, model_path: Path | str) -> None:
        try:
            import mediapipe as mp
            from mediapipe.tasks.python import BaseOptions, vision
        except ImportError as exc:  # pragma: no cover - phụ thuộc tùy chọn
            raise RuntimeError("Cần cài phần tùy chọn: argus-vision[face] (mediapipe)") from exc
        path = Path(model_path)
        if not path.exists():
            raise FileNotFoundError(f"Không thấy {path} — chạy scripts/fetch_models.py --edge")
        self._mp = mp
        opts = vision.FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(path)),
            running_mode=vision.RunningMode.IMAGE,
            num_faces=1,
            min_face_detection_confidence=0.4,
            min_face_presence_confidence=0.4,
            output_face_blendshapes=True,
            output_facial_transformation_matrixes=False,
        )
        self._lm = vision.FaceLandmarker.create_from_options(opts)

    def analyze(self, crop_bgr: npt.NDArray[np.uint8]) -> FaceMeshResult | None:
        if crop_bgr.size == 0:
            return None
        h, w = crop_bgr.shape[:2]
        rgb = np.ascontiguousarray(cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2RGB))
        res = self._lm.detect(self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb))
        if not res.face_landmarks:
            return None
        pts = np.array(
            [(p.x * w, p.y * h, p.z * w) for p in res.face_landmarks[0]], dtype=np.float32
        )
        mid = (pts[CHEEK_R_IMG_LEFT] + pts[CHEEK_L_IMG_RIGHT]) / 2.0
        v = pts[NOSE_TIP] - mid  # z âm = gần camera hơn
        yaw = math.degrees(math.atan2(float(v[0]), float(-v[2]) + 1e-6))
        pitch = -math.degrees(math.atan2(float(v[1]), math.hypot(float(v[0]), float(-v[2])) + 1e-6))
        face_h = float(np.linalg.norm(pts[FOREHEAD, :2] - pts[CHIN, :2])) or 1.0
        mouth_ratio = float(np.linalg.norm(pts[UPPER_LIP, :2] - pts[LOWER_LIP, :2])) / face_h
        bs = {
            c.category_name: float(c.score)
            for c in (res.face_blendshapes[0] if res.face_blendshapes else [])
        }
        gaze_x = (
            (bs.get("eyeLookOutLeft", 0.0) + bs.get("eyeLookInRight", 0.0))
            - (bs.get("eyeLookInLeft", 0.0) + bs.get("eyeLookOutRight", 0.0))
        ) / 2.0
        return FaceMeshResult(
            pose=HeadPose(yaw=yaw, pitch=pitch, conf=0.9, source="facemesh"),
            jaw_open=bs.get("jawOpen", mouth_ratio * 4.0),
            mouth_ratio=mouth_ratio,
            gaze_x=float(np.clip(gaze_x, -1.0, 1.0)),
            blendshapes=bs,
        )

    def close(self) -> None:
        self._lm.close()


class MouthActivity:
    """Độ dao động của miệng trong cửa sổ trượt — nói chuyện tạo dao động 2–8 Hz của jawOpen."""

    def __init__(self, window_s: float = 1.5) -> None:
        self.window_s = window_s
        self._buf: deque[tuple[float, float]] = deque()

    def update(self, ts: float, jaw_open: float) -> float:
        self._buf.append((ts, jaw_open))
        while self._buf and ts - self._buf[0][0] > self.window_s:
            self._buf.popleft()
        if len(self._buf) < 4:
            return 0.0
        vals = np.array([v for _, v in self._buf], dtype=np.float32)
        std = float(vals.std())
        mean_abs_diff = float(np.abs(np.diff(vals)).mean())
        # 0 khi miệng yên; ~1 khi dao động rõ (std ≥ 0.1 hoặc thay đổi khung-khung ≥ 0.08)
        return float(np.clip(max(std / 0.1, mean_abs_diff / 0.08), 0.0, 1.0))
