"""Ước lượng hướng đầu.

Hai nguồn, cùng một quy ước dấu (theo hệ tọa độ ẢNH, ảnh KHÔNG lật gương):
- yaw  > 0 : mặt quay về phía +x của ảnh (bên phải ảnh) — tức về bên TRÁI của thí sinh.
- pitch < 0 : cúi xuống; pitch > 0 : ngẩng lên.

1. `head_pose_from_keypoints` — thô nhưng chạy cho MỌI người ở mọi khoảng cách (keypoint COCO).
   Mô hình nhân trắc học: mũi nhô trước trục hai tai một đoạn d ≈ 1.3 × nửa khoảng cách hai tai
   (a); khi quay một góc θ: lệch mũi/(nửa khoảng cách tai trên ảnh) = (d/a)·tanθ ⇒ θ = atan(r/1.3).
   Với cặp mắt: mũi nhô trước mặt phẳng mắt ≈ 0.62 × nửa khoảng cách hai mắt ⇒ θ = atan(r/0.62).
2. `facemesh.FaceMesh` — chính xác (478 điểm 3D + blendshape), dùng khi mặt đủ lớn (desk-cam, ghế gần).

Ước lượng tuyệt đối có sai số hệ thống do góc đặt camera; vì vậy tín hiệu hành vi luôn dùng độ lệch
so với ĐƯỜNG CƠ SỞ riêng của từng thí sinh (`HeadBaseline`) — Phần V.2.e của kế hoạch.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass

import numpy as np

from argus_vision.types import L_EAR, L_EYE, L_SHOULDER, NOSE, R_EAR, R_EYE, R_SHOULDER, Person

NOSE_EAR_RATIO = 1.3
NOSE_EYE_RATIO = 0.62
HEAD_W_PER_EYE_DIST = 2.3  # bề rộng đầu (tai–tai) ≈ 2.3 × khoảng cách hai mắt
#: Mũi cao hơn đường vai ≈ 0.625 × bề rộng vai khi đầu thẳng; cúi θ ⇒ mũi hạ ≈ 0.25·sinθ × bề rộng vai
NOSE_SHOULDER_REST = 0.625
NOSE_PITCH_GAIN = 0.25


@dataclass(slots=True)
class HeadPose:
    yaw: float
    pitch: float
    conf: float
    source: str = "keypoints"
    frontal: bool = True


def head_pose_from_keypoints(p: Person, min_conf: float = 0.3) -> HeadPose | None:
    nose = p.kp(NOSE, min_conf)
    le, re = p.kp(L_EYE, min_conf), p.kp(R_EYE, min_conf)
    lear, rear = p.kp(L_EAR, min_conf), p.kp(R_EAR, min_conf)
    kc = p.keypoints[:, 2]
    if nose is None:
        if lear is not None and rear is not None and le is None and re is None:
            # Thấy hai tai nhưng không thấy mũi/mắt ⇒ quay lưng về camera
            return HeadPose(
                yaw=180.0, pitch=0.0, conf=float(min(kc[L_EAR], kc[R_EAR])) * 0.5, frontal=False
            )
        return None

    estimates: list[tuple[float, float]] = []  # (yaw, trọng số)
    head_w: float | None = None
    if lear is not None and rear is not None:
        half = abs(lear[0] - rear[0]) / 2.0
        mid = (lear[0] + rear[0]) / 2.0
        if half > 1e-3:
            r = (nose[0] - mid) / half
            estimates.append(
                (
                    math.degrees(math.atan(r / NOSE_EAR_RATIO)),
                    float(min(kc[L_EAR], kc[R_EAR], kc[NOSE])),
                )
            )
        head_w = math.hypot(lear[0] - rear[0], lear[1] - rear[1])
    if le is not None and re is not None:
        half = abs(le[0] - re[0]) / 2.0
        mid = (le[0] + re[0]) / 2.0
        if half > 1e-3:
            r = (nose[0] - mid) / half
            estimates.append(
                (
                    math.degrees(math.atan(r / NOSE_EYE_RATIO)),
                    float(min(kc[L_EYE], kc[R_EYE], kc[NOSE])) * 1.2,
                )
            )
        if head_w is None:
            head_w = math.hypot(le[0] - re[0], le[1] - re[1]) * HEAD_W_PER_EYE_DIST
    if not estimates:
        # Chỉ thấy một bên tai ⇒ đầu quay mạnh; tai còn thấy nằm ở phía NGƯỢC hướng quay
        ear = lear if lear is not None else rear
        if ear is None:
            return None
        sign = 1.0 if nose[0] > ear[0] else -1.0
        eye_seen = (le is not None) + (re is not None)
        yaw = sign * (60.0 if eye_seen >= 1 else 75.0)
        return HeadPose(yaw=yaw, pitch=0.0, conf=float(kc[NOSE]) * 0.5)

    wsum = sum(w for _, w in estimates)
    yaw = sum(y * w for y, w in estimates) / max(wsum, 1e-6)
    pitch = 0.0
    ls, rs = p.kp(L_SHOULDER, min_conf), p.kp(R_SHOULDER, min_conf)
    sw = math.hypot(ls[0] - rs[0], ls[1] - rs[1]) if ls and rs else 0.0
    if ls and rs and sw > 1e-3:
        # Theo đường vai: không đổi khi quay đầu (yaw) ⇒ bền hơn khi chỉ thấy một bên tai
        v = ((ls[1] + rs[1]) / 2.0 - nose[1]) / sw
        pitch = math.degrees(
            math.asin(float(np.clip((v - NOSE_SHOULDER_REST) / NOSE_PITCH_GAIN, -1.0, 1.0)))
        )
    elif head_w and head_w > 1e-3 and lear is not None and rear is not None:
        width = head_w / max(0.35, math.cos(math.radians(yaw)))
        v = ((lear[1] + rear[1]) / 2.0 - nose[1]) / width
        pitch = math.degrees(math.asin(float(np.clip(v * 1.5, -1.0, 1.0))))
    conf = float(np.clip(wsum / len(estimates), 0.0, 1.0))
    return HeadPose(yaw=float(yaw), pitch=float(pitch), conf=conf)


class HeadBaseline:
    """Đường cơ sở tư thế đầu của một thí sinh: trung vị trượt của yaw/pitch khi ngồi làm bài.

    Thu thập trong `window_s` đầu tiên (mặc định 60 s), sau đó cập nhật chậm bằng trung vị của
    cửa sổ dài nhưng CHỈ với mẫu gần đường cơ sở (|Δ| < gate) — để chính hành vi gian lận kéo dài
    không "dạy" đường cơ sở trôi theo.
    """

    def __init__(self, window_s: float = 60.0, gate_deg: float = 20.0, maxlen: int = 600) -> None:
        self.window_s = window_s
        self.gate = gate_deg
        self._samples: deque[tuple[float, float, float]] = deque(maxlen=maxlen)
        self._first_ts: float | None = None
        self.yaw0: float | None = None
        self.pitch0: float | None = None

    @property
    def ready(self) -> bool:
        return self.yaw0 is not None

    def update(self, ts: float, pose: HeadPose) -> None:
        if not pose.frontal or pose.conf < 0.35:
            return
        if self._first_ts is None:
            self._first_ts = ts
        if (
            self.yaw0 is not None
            and self.pitch0 is not None
            and (abs(pose.yaw - self.yaw0) > self.gate or abs(pose.pitch - self.pitch0) > self.gate)
        ):
            return
        self._samples.append((ts, pose.yaw, pose.pitch))
        if ts - self._first_ts >= min(self.window_s, 15.0) and len(self._samples) >= 10:
            arr = np.asarray(self._samples)
            self.yaw0 = float(np.median(arr[:, 1]))
            self.pitch0 = float(np.median(arr[:, 2]))

    def delta(self, pose: HeadPose) -> tuple[float, float] | None:
        if self.yaw0 is None or self.pitch0 is None:
            return None
        return pose.yaw - self.yaw0, pose.pitch - self.pitch0
