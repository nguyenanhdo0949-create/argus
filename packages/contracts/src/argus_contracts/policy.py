"""Hồ sơ chính sách giám sát (Phần VI.13) — gắn cố định vào ca thi khi mở ca.

Mọi ngưỡng tính theo GIÂY (không theo số khung hình) — khắc phục lỗi B11 của v1.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import ConfigDict, Field, model_validator

from argus_contracts.base import ApiModel
from argus_contracts.enums import Behavior, ExamMode


class SessionPhase(StrEnum):
    DISTRIBUTION = "DISTRIBUTION"  # phát đề
    WORKING = "WORKING"  # làm bài
    FINAL_MINUTES = "FINAL_MINUTES"  # 15 phút cuối
    COLLECTION = "COLLECTION"  # thu bài


class BehaviorParams(ApiModel):
    """Tham số máy trạng thái + fusion cho một hành vi.

    theta_on/theta_off: ngưỡng hysteresis trên tín hiệu đã làm mượt (0..1).
    t_on/t_off: thời gian (giây) tín hiệu phải vượt/dưới ngưỡng liên tục.
    log_lr: tỷ số hợp lý log mặc định của sự kiện (hiệu chỉnh lại ở P4).
    half_life_s: chu kỳ bán rã của đóng góp vào log-odds.
    """

    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    theta_on: float = Field(0.6, ge=0, le=1)
    theta_off: float = Field(0.4, ge=0, le=1)
    t_on: float = Field(1.0, ge=0)
    t_off: float = Field(2.0, ge=0)
    weight: float = Field(1.0, ge=0)
    log_lr: float = Field(2.0, ge=-10, le=10)
    half_life_s: float = Field(600.0, gt=0)

    @model_validator(mode="after")
    def _hysteresis(self) -> BehaviorParams:
        if self.theta_off >= self.theta_on:
            raise ValueError("theta_off phải nhỏ hơn theta_on (hysteresis)")
        return self


class PolicyProfile(ApiModel):
    model_config = ConfigDict(extra="forbid")

    name: str = "Mặc định"
    version: int = 1
    mode: ExamMode = ExamMode.HALL
    behaviors: dict[Behavior, BehaviorParams] = Field(default_factory=dict)
    allowed_objects: list[str] = Field(default_factory=lambda: ["exam_paper", "pen"])
    base_rate: float = Field(0.02, gt=0, lt=1, description="Tỷ lệ nền π của hành vi bất thường")
    alert_threshold: float = Field(0.5, gt=0, lt=1, description="Ngưỡng P_c(t) để mở vụ việc")
    max_alerts_per_5min: int = Field(3, ge=1)
    incident_merge_gap_s: float = Field(30.0, ge=0)
    escalate_after_s: float = Field(60.0, gt=0)
    baseline_window_s: float = Field(60.0, ge=10)
    absence_grace_s: float = Field(8.0, ge=0)
    reverify_interval_s: float = Field(600.0, ge=60)
    face_match_threshold: float = Field(0.363, ge=0, le=1, description="Ngưỡng cosine của SFace")
    final_minutes: int = Field(15, ge=0)

    def params(self, behavior: Behavior) -> BehaviorParams:
        return self.behaviors.get(behavior, DEFAULT_BEHAVIOR_PARAMS.get(behavior, BehaviorParams()))


#: Tham số khởi điểm (chuyên gia đặt) — sẽ được hiệu chỉnh bằng dữ liệu ở giai đoạn P4.
DEFAULT_BEHAVIOR_PARAMS: dict[Behavior, BehaviorParams] = {
    Behavior.V01_IDENTITY_MISMATCH: BehaviorParams(
        theta_on=0.7, theta_off=0.4, t_on=3.0, t_off=5.0, log_lr=4.0, half_life_s=3600
    ),
    Behavior.V02_ABSENCE: BehaviorParams(
        theta_on=0.7, theta_off=0.3, t_on=8.0, t_off=2.0, log_lr=2.5, half_life_s=900
    ),
    Behavior.V03_EXTRA_PERSON: BehaviorParams(
        theta_on=0.6, theta_off=0.3, t_on=2.0, t_off=3.0, log_lr=3.0, half_life_s=900
    ),
    Behavior.V04_PHONE_USE: BehaviorParams(
        theta_on=0.55, theta_off=0.3, t_on=0.8, t_off=2.0, log_lr=4.5, half_life_s=1800
    ),
    Behavior.V05_WEARABLE: BehaviorParams(
        theta_on=0.6, theta_off=0.35, t_on=1.5, t_off=3.0, log_lr=2.5, half_life_s=1800
    ),
    Behavior.V06_EARPIECE: BehaviorParams(
        theta_on=0.6, theta_off=0.35, t_on=5.0, t_off=10.0, log_lr=2.0, half_life_s=1800
    ),
    Behavior.V07_NOTES: BehaviorParams(
        theta_on=0.6, theta_off=0.35, t_on=2.0, t_off=3.0, log_lr=3.0, half_life_s=1800
    ),
    Behavior.V08_LOOKING_AT_NEIGHBOR: BehaviorParams(
        theta_on=0.65, theta_off=0.4, t_on=2.0, t_off=1.5, log_lr=1.4, half_life_s=300
    ),
    Behavior.V09_TALKING: BehaviorParams(
        theta_on=0.6, theta_off=0.35, t_on=2.0, t_off=3.0, log_lr=2.0, half_life_s=600
    ),
    Behavior.V10_PASSING_OBJECT: BehaviorParams(
        theta_on=0.6, theta_off=0.3, t_on=0.6, t_off=1.5, log_lr=3.5, half_life_s=1800
    ),
    Behavior.V11_SIGNALING: BehaviorParams(enabled=False, log_lr=0.8, half_life_s=300),
    Behavior.V12_PHOTO_OF_EXAM: BehaviorParams(
        theta_on=0.6, theta_off=0.3, t_on=0.5, t_off=2.0, log_lr=4.5, half_life_s=3600
    ),
    Behavior.V13_DIGITAL_VIOLATION: BehaviorParams(
        theta_on=0.5, theta_off=0.2, t_on=0.0, t_off=1.0, log_lr=2.5, half_life_s=900
    ),
    Behavior.V14_KEYSTROKE_ANOMALY: BehaviorParams(
        theta_on=0.7, theta_off=0.4, t_on=30.0, t_off=30.0, log_lr=2.0, half_life_s=1800
    ),
    Behavior.V15_SECOND_VOICE: BehaviorParams(
        theta_on=0.6, theta_off=0.35, t_on=2.0, t_off=3.0, log_lr=2.5, half_life_s=900
    ),
    Behavior.V16_CAMERA_TAMPER: BehaviorParams(
        theta_on=0.6, theta_off=0.3, t_on=2.0, t_off=3.0, log_lr=3.0, half_life_s=1800
    ),
    Behavior.V17_COLLUSION: BehaviorParams(enabled=False, log_lr=0.0),
    Behavior.V18_RF_ANOMALY: BehaviorParams(
        theta_on=0.6, theta_off=0.3, t_on=20.0, t_off=30.0, log_lr=1.5, half_life_s=1800
    ),
}


def default_policy(mode: ExamMode = ExamMode.HALL) -> PolicyProfile:
    """Hồ sơ mặc định: chỉ bật các hành vi phù hợp với chế độ thi."""
    from argus_contracts.enums import BEHAVIOR_META

    behaviors = {
        b: p.model_copy(update={"enabled": p.enabled and mode in BEHAVIOR_META[b].modes})
        for b, p in DEFAULT_BEHAVIOR_PARAMS.items()
    }
    allowed = ["exam_paper", "pen"] + (
        ["laptop", "keyboard", "mouse"] if mode is not ExamMode.HALL else []
    )
    return PolicyProfile(mode=mode, behaviors=behaviors, allowed_objects=allowed)
