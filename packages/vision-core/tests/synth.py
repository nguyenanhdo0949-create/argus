"""Sinh dữ liệu tổng hợp có đáp án đúng (ground truth) cho kiểm thử thị giác."""

from __future__ import annotations

import math
import uuid
from datetime import UTC, datetime, timedelta

import numpy as np
from argus_contracts import CameraConfig, EdgeSessionConfig, ExamMode, SeatConfig, default_policy
from argus_vision.types import Box, Person

A, D_NOSE, E, D_EYE = 0.075, 0.0975, 0.032, 0.0777  # mét — mô hình đầu (xem headpose.py)


def make_person(
    hx: float,
    hy: float,
    s: float = 100.0,
    yaw_deg: float = 0.0,
    pitch_deg: float = 0.0,
    score: float = 0.9,
    hips: bool = True,
    wrists: tuple[tuple[float, float], tuple[float, float]] | None = None,
) -> Person:
    """Người ngồi nhìn về camera; (hx, hy) = tâm đầu trên ảnh; s = px/m; yaw > 0 quay về phải ảnh."""
    t = math.radians(yaw_deg)
    pt = math.radians(pitch_deg)
    kp = np.zeros((17, 3), np.float32)

    def rot(x: float, z: float, y: float = 0.0) -> tuple[float, float, float]:
        # quay quanh trục dọc (yaw) rồi quanh trục ngang (pitch, nhìn xuống ⇒ điểm phía trước đi xuống)
        X, Z = x * math.cos(t) + z * math.sin(t), -x * math.sin(t) + z * math.cos(t)
        Y = y - Z * math.sin(pt)
        return X, Y, Z

    def put(i: int, x: float, z: float, y: float = 0.0) -> None:
        X, Y, Z = rot(x, z, y)
        visible = Z > -0.4 * A
        kp[i] = (hx + X * s, hy + Y * s, 0.9 if visible else 0.05)

    put(0, 0.0, D_NOSE)
    put(1, E, D_EYE)
    put(2, -E, D_EYE)
    put(3, A, 0.0)
    put(4, -A, 0.0)
    kp[5] = (hx + 0.2 * s, hy + 0.25 * s, 0.9)
    kp[6] = (hx - 0.2 * s, hy + 0.25 * s, 0.9)
    kp[7] = (hx + 0.25 * s, hy + 0.45 * s, 0.8)
    kp[8] = (hx - 0.25 * s, hy + 0.45 * s, 0.8)
    if wrists is None:
        wrists = ((hx + 0.15 * s, hy + 0.5 * s), (hx - 0.15 * s, hy + 0.5 * s))
    kp[9] = (*wrists[0], 0.8)
    kp[10] = (*wrists[1], 0.8)
    if hips:
        kp[11] = (hx + 0.15 * s, hy + 0.75 * s, 0.7)
        kp[12] = (hx - 0.15 * s, hy + 0.75 * s, 0.7)
    box = Box(hx - 0.3 * s, hy - 0.15 * s, hx + 0.3 * s, hy + 0.8 * s)
    return Person(box, score, kp)


#: ảnh (u, v) → phòng (x, y) = ((u − 100)/100, (v − 50)/100)
H_TOPDOWN = [[0.01, 0.0, -1.0], [0.0, 0.01, -0.5], [0.0, 0.0, 1.0]]


def seat_to_head(x_m: float, y_m: float, s: float = 100.0) -> tuple[float, float]:
    """Vị trí tâm đầu sao cho điểm neo thân (vai→hông 60%) rơi đúng điểm ghế trên ảnh."""
    u, v = 100 + 100 * x_m, 50 + 100 * y_m
    # neo = vai_y + 0.6·(hông_y − vai_y) = hy + 0.25s + 0.6·0.5s = hy + 0.55s
    return u, v - 0.55 * s


def session_config(
    rows: int = 2,
    cols: int = 3,
    spacing: float = 1.2,
    homography: list[list[float]] | None = H_TOPDOWN,
    mode: ExamMode = ExamMode.HALL,
    role: str = "room_front",
    start_offset_min: float = -10,
) -> EdgeSessionConfig:
    seats = []
    for r in range(rows):
        for c in range(cols):
            seats.append(
                SeatConfig(
                    seat_id=uuid.uuid4(),
                    label=f"{chr(65 + r)}{c + 1}",
                    row=r,
                    col=c,
                    x_m=1.0 + c * spacing,
                    y_m=1.0 + r * spacing,
                    candidate_id=uuid.uuid4(),
                    seat_assignment_id=uuid.uuid4(),
                )
            )
    now = datetime.now(UTC)
    return EdgeSessionConfig(
        session_id=uuid.uuid4(),
        room_id=uuid.uuid4(),
        room_code="T101",
        starts_at=now + timedelta(minutes=start_offset_min),
        ends_at=now + timedelta(minutes=90),
        policy=default_policy(mode),
        seats=seats,
        cameras=[
            CameraConfig(camera_id="cam-1", source="file:test", role=role, homography=homography)
        ],
    )
