"""Bảng mã dùng chung: hành vi vi phạm (V01–V18), mức độ, trạng thái, vai trò."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Severity(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"

    @property
    def weight(self) -> float:
        """Trọng số dùng khi xếp hàng đợi ưu tiên (Phần VI.8 của kế hoạch)."""
        return {"LOW": 0.5, "MEDIUM": 1.0, "HIGH": 2.0, "CRITICAL": 4.0}[self.value]


class ExamMode(StrEnum):
    HALL = "HALL"  # phòng thi giấy, camera phòng
    CBT = "CBT"  # phòng máy
    REMOTE = "REMOTE"  # thi từ xa


class BehaviorFamily(StrEnum):
    """Nhóm hành vi — dùng để gộp sự kiện thành vụ việc và chia chu kỳ bán rã."""

    IDENTITY = "IDENTITY"
    PRESENCE = "PRESENCE"
    DEVICE = "DEVICE"
    MATERIAL = "MATERIAL"
    ATTENTION = "ATTENTION"
    COMMUNICATION = "COMMUNICATION"
    DIGITAL = "DIGITAL"
    TAMPER = "TAMPER"
    POST_EXAM = "POST_EXAM"


class Behavior(StrEnum):
    V01_IDENTITY_MISMATCH = "V01_IDENTITY_MISMATCH"
    V02_ABSENCE = "V02_ABSENCE"
    V03_EXTRA_PERSON = "V03_EXTRA_PERSON"
    V04_PHONE_USE = "V04_PHONE_USE"
    V05_WEARABLE = "V05_WEARABLE"
    V06_EARPIECE = "V06_EARPIECE"
    V07_NOTES = "V07_NOTES"
    V08_LOOKING_AT_NEIGHBOR = "V08_LOOKING_AT_NEIGHBOR"
    V09_TALKING = "V09_TALKING"
    V10_PASSING_OBJECT = "V10_PASSING_OBJECT"
    V11_SIGNALING = "V11_SIGNALING"
    V12_PHOTO_OF_EXAM = "V12_PHOTO_OF_EXAM"
    V13_DIGITAL_VIOLATION = "V13_DIGITAL_VIOLATION"
    V14_KEYSTROKE_ANOMALY = "V14_KEYSTROKE_ANOMALY"
    V15_SECOND_VOICE = "V15_SECOND_VOICE"
    V16_CAMERA_TAMPER = "V16_CAMERA_TAMPER"
    V17_COLLUSION = "V17_COLLUSION"
    V18_RF_ANOMALY = "V18_RF_ANOMALY"


@dataclass(frozen=True, slots=True)
class BehaviorMeta:
    name_vi: str
    family: BehaviorFamily
    default_severity: Severity
    modes: frozenset[ExamMode]
    experimental: bool = False
    #: Hành vi "mềm" (tín hiệu yếu, dễ báo giả): Core chỉ mở vụ việc mới khi xác suất hợp nhất
    #: P_c(t) do Edge tính ≥ alert_threshold; dưới ngưỡng thì sự kiện chỉ được lưu để cộng dồn.
    gated: bool = False


_ALL = frozenset(ExamMode)
_HALL_CBT = frozenset({ExamMode.HALL, ExamMode.CBT})
_DIGITAL = frozenset({ExamMode.CBT, ExamMode.REMOTE})

BEHAVIOR_META: dict[Behavior, BehaviorMeta] = {
    Behavior.V01_IDENTITY_MISMATCH: BehaviorMeta(
        "Thi hộ / sai danh tính", BehaviorFamily.IDENTITY, Severity.CRITICAL, _ALL
    ),
    Behavior.V02_ABSENCE: BehaviorMeta(
        "Vắng mặt / rời chỗ không phép", BehaviorFamily.PRESENCE, Severity.HIGH, _ALL
    ),
    Behavior.V03_EXTRA_PERSON: BehaviorMeta(
        "Người lạ trong vùng ghế", BehaviorFamily.PRESENCE, Severity.HIGH, _ALL
    ),
    Behavior.V04_PHONE_USE: BehaviorMeta(
        "Sử dụng điện thoại", BehaviorFamily.DEVICE, Severity.CRITICAL, _ALL
    ),
    Behavior.V05_WEARABLE: BehaviorMeta(
        "Thiết bị đeo thông minh", BehaviorFamily.DEVICE, Severity.HIGH, _ALL
    ),
    Behavior.V06_EARPIECE: BehaviorMeta(
        "Tai nghe siêu nhỏ / Bluetooth", BehaviorFamily.DEVICE, Severity.HIGH, _HALL_CBT, gated=True
    ),
    Behavior.V07_NOTES: BehaviorMeta(
        "Tài liệu, phao", BehaviorFamily.MATERIAL, Severity.HIGH, _ALL
    ),
    Behavior.V08_LOOKING_AT_NEIGHBOR: BehaviorMeta(
        "Nhìn bài người khác", BehaviorFamily.ATTENTION, Severity.MEDIUM, _HALL_CBT, gated=True
    ),
    Behavior.V09_TALKING: BehaviorMeta(
        "Trao đổi, thì thầm", BehaviorFamily.COMMUNICATION, Severity.HIGH, _ALL, gated=True
    ),
    Behavior.V10_PASSING_OBJECT: BehaviorMeta(
        "Chuyền tài liệu/vật", BehaviorFamily.COMMUNICATION, Severity.HIGH, _HALL_CBT
    ),
    Behavior.V11_SIGNALING: BehaviorMeta(
        "Ra ám hiệu",
        BehaviorFamily.COMMUNICATION,
        Severity.LOW,
        frozenset({ExamMode.HALL}),
        experimental=True,
        gated=True,
    ),
    Behavior.V12_PHOTO_OF_EXAM: BehaviorMeta(
        "Chụp đề đưa ra ngoài", BehaviorFamily.DEVICE, Severity.CRITICAL, _ALL
    ),
    Behavior.V13_DIGITAL_VIOLATION: BehaviorMeta(
        "Gian lận trên máy thi", BehaviorFamily.DIGITAL, Severity.HIGH, _DIGITAL
    ),
    Behavior.V14_KEYSTROKE_ANOMALY: BehaviorMeta(
        "Người khác làm thay trên máy", BehaviorFamily.DIGITAL, Severity.HIGH, _DIGITAL, gated=True
    ),
    Behavior.V15_SECOND_VOICE: BehaviorMeta(
        "Giọng nói thứ hai",
        BehaviorFamily.COMMUNICATION,
        Severity.HIGH,
        frozenset({ExamMode.REMOTE}),
    ),
    Behavior.V16_CAMERA_TAMPER: BehaviorMeta(
        "Phá hoại/giả mạo camera", BehaviorFamily.TAMPER, Severity.CRITICAL, _ALL
    ),
    Behavior.V17_COLLUSION: BehaviorMeta(
        "Thông đồng (hậu kiểm)", BehaviorFamily.POST_EXAM, Severity.HIGH, _ALL
    ),
    Behavior.V18_RF_ANOMALY: BehaviorMeta(
        "Phát sóng vô tuyến bất thường", BehaviorFamily.DEVICE, Severity.HIGH, _HALL_CBT, gated=True
    ),
}


class EventState(StrEnum):
    """Vòng đời một DetectionEvent do máy trạng thái hành vi ở Edge phát ra."""

    ACTIVE = "ACTIVE"
    UPDATED = "UPDATED"
    ENDED = "ENDED"


class SessionStatus(StrEnum):
    DRAFT = "DRAFT"
    SCHEDULED = "SCHEDULED"
    CHECK_IN = "CHECK_IN"
    IN_PROGRESS = "IN_PROGRESS"
    PAUSED = "PAUSED"
    ENDED = "ENDED"
    SEALED = "SEALED"
    ARCHIVED = "ARCHIVED"
    CANCELLED = "CANCELLED"


class IncidentStatus(StrEnum):
    OPEN = "OPEN"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    ESCALATED = "ESCALATED"
    CONFIRMED = "CONFIRMED"
    DISMISSED = "DISMISSED"
    MERGED = "MERGED"
    DECIDED = "DECIDED"
    APPEALED = "APPEALED"
    UPHELD = "UPHELD"
    OVERTURNED = "OVERTURNED"
    CLOSED = "CLOSED"


class Role(StrEnum):
    ORG_ADMIN = "ORG_ADMIN"
    EXAM_COORDINATOR = "EXAM_COORDINATOR"
    CHIEF_PROCTOR = "CHIEF_PROCTOR"
    PROCTOR = "PROCTOR"
    REVIEWER = "REVIEWER"
    AUDITOR = "AUDITOR"
