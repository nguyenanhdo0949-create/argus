"""Kiểu dữ liệu cơ bản của pipeline thị giác."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import numpy.typing as npt

# Chỉ số keypoint COCO-17 (YOLO-pose)
NOSE, L_EYE, R_EYE, L_EAR, R_EAR = 0, 1, 2, 3, 4
L_SHOULDER, R_SHOULDER, L_ELBOW, R_ELBOW, L_WRIST, R_WRIST = 5, 6, 7, 8, 9, 10
L_HIP, R_HIP = 11, 12


@dataclass(slots=True)
class Box:
    x1: float
    y1: float
    x2: float
    y2: float

    @property
    def w(self) -> float:
        return max(0.0, self.x2 - self.x1)

    @property
    def h(self) -> float:
        return max(0.0, self.y2 - self.y1)

    @property
    def cx(self) -> float:
        return (self.x1 + self.x2) / 2.0

    @property
    def cy(self) -> float:
        return (self.y1 + self.y2) / 2.0

    @property
    def area(self) -> float:
        return self.w * self.h

    def iou(self, other: Box) -> float:
        ix = max(0.0, min(self.x2, other.x2) - max(self.x1, other.x1))
        iy = max(0.0, min(self.y2, other.y2) - max(self.y1, other.y1))
        inter = ix * iy
        union = self.area + other.area - inter
        return inter / union if union > 0 else 0.0

    def contains(self, x: float, y: float) -> bool:
        return self.x1 <= x <= self.x2 and self.y1 <= y <= self.y2

    def expand(self, frac: float, width: int, height: int) -> Box:
        dx, dy = self.w * frac, self.h * frac
        return Box(
            max(0.0, self.x1 - dx),
            max(0.0, self.y1 - dy),
            min(width - 1.0, self.x2 + dx),
            min(height - 1.0, self.y2 + dy),
        )

    def as_tuple(self) -> tuple[float, float, float, float]:
        return (self.x1, self.y1, self.x2, self.y2)


@dataclass(slots=True)
class Detection:
    box: Box
    score: float
    cls: int
    label: str


@dataclass(slots=True)
class Person:
    box: Box
    score: float
    #: (17, 3): x, y, độ tin cậy — tọa độ pixel ảnh gốc
    keypoints: npt.NDArray[np.float32] = field(
        default_factory=lambda: np.zeros((17, 3), np.float32)
    )

    def kp(self, idx: int, min_conf: float = 0.3) -> tuple[float, float] | None:
        x, y, c = self.keypoints[idx]
        return (float(x), float(y)) if c >= min_conf else None
