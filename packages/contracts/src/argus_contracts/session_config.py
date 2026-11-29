"""Cấu hình ca thi mà Core gửi xuống Edge khi mở ca.

Lưu ý quyền riêng tư: cấu hình KHÔNG chứa mẫu sinh trắc học. Edge gửi embedding thăm dò lên
Core để xác thực 1:1 — mẫu khuôn mặt không bao giờ rời Core (Phần V.2.g).
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from pydantic import AwareDatetime, ConfigDict, Field

from argus_contracts.base import ApiModel
from argus_contracts.policy import PolicyProfile

Point2D = Annotated[list[float], Field(min_length=2, max_length=2)]


class SeatConfig(ApiModel):
    model_config = ConfigDict(extra="forbid")

    seat_id: UUID
    label: str
    row: int
    col: int
    x_m: float
    y_m: float
    orientation_deg: float = 0.0
    candidate_id: UUID | None = None
    seat_assignment_id: UUID | None = None
    accommodation: dict[str, float] = Field(default_factory=dict)


class CameraConfig(ApiModel):
    model_config = ConfigDict(extra="forbid")

    camera_id: str
    source: str = Field(description="rtsp://…, usb:0, file:…")
    role: str = Field("room_front", description="room_front | room_back | desk")
    #: Homography 3×3 ánh xạ điểm ảnh (mặt phẳng bàn) → tọa độ sơ đồ phòng (mét).
    homography: list[list[float]] | None = None
    #: Hướng nhìn của camera trong hệ tọa độ phòng (độ), dùng đổi góc đầu sang hệ phòng.
    yaw_deg: float = 0.0
    desk_line_y: float | None = Field(
        default=None, description="Tọa độ y (pixel chuẩn hóa) của mép bàn cho chế độ desk-cam"
    )
    #: Ghế do camera phụ trách (desk-cam: đúng 1 ghế; rỗng = mọi ghế nhìn thấy được qua homography)
    seat_ids: list[UUID] = Field(default_factory=list)


class EdgeSessionConfig(ApiModel):
    model_config = ConfigDict(extra="forbid")

    session_id: UUID
    room_id: UUID
    room_code: str
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    policy: PolicyProfile
    seats: list[SeatConfig]
    cameras: list[CameraConfig]
    neighbor_distance_m: float = 1.6
