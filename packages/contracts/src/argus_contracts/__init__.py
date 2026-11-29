"""ARGUS contracts — nguồn sự thật duy nhất cho dữ liệu trao đổi giữa Edge và Core.

Mọi thay đổi lược đồ phải tăng phiên bản trong trường `schema` (vd `argus.detection_event.v2`)
để Core xử lý song song nhiều phiên bản Edge trong giai đoạn nâng cấp cuốn chiếu.
"""

from argus_contracts.enums import (
    BEHAVIOR_META,
    Behavior,
    BehaviorFamily,
    BehaviorMeta,
    EventState,
    ExamMode,
    IncidentStatus,
    Role,
    SessionStatus,
    Severity,
)
from argus_contracts.events import (
    DetectionEvent,
    EdgeHeartbeat,
    EventBatch,
    EvidenceRef,
    SignalMinute,
)
from argus_contracts.policy import (
    DEFAULT_BEHAVIOR_PARAMS,
    BehaviorParams,
    PolicyProfile,
    SessionPhase,
    default_policy,
)
from argus_contracts.session_config import CameraConfig, EdgeSessionConfig, SeatConfig

__all__ = [
    "BEHAVIOR_META",
    "DEFAULT_BEHAVIOR_PARAMS",
    "Behavior",
    "BehaviorFamily",
    "BehaviorMeta",
    "BehaviorParams",
    "CameraConfig",
    "DetectionEvent",
    "EdgeHeartbeat",
    "EdgeSessionConfig",
    "EventBatch",
    "EventState",
    "EvidenceRef",
    "ExamMode",
    "IncidentStatus",
    "PolicyProfile",
    "Role",
    "SeatConfig",
    "SessionPhase",
    "SessionStatus",
    "Severity",
    "SignalMinute",
    "default_policy",
]
