"""Lược đồ sự kiện Edge → Core (Phụ lục C của kế hoạch).

Quy tắc:
- `event_id` là UUIDv7 do Edge sinh → Core khử trùng khi Edge gửi lại (store-and-forward).
- `seq` tăng đơn điệu theo từng Edge → Core phát hiện mất gói.
- Mọi thời điểm là UTC có múi giờ (aware datetime).
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, ConfigDict, Field, field_validator, model_validator

from argus_contracts.base import ApiModel
from argus_contracts.enums import Behavior, EventState

Probability = Annotated[float, Field(ge=0.0, le=1.0)]
Sha256Hex = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class _Strict(ApiModel):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)


class EvidenceRef(_Strict):
    type: Literal["clip", "frame", "audio", "rf_log"]
    storage_key: str = Field(min_length=3, max_length=512)
    sha256: Sha256Hex
    size: int = Field(ge=0)
    mime: str = "application/octet-stream"
    captured_from: AwareDatetime
    captured_to: AwareDatetime
    camera_id: str | None = None

    @model_validator(mode="after")
    def _range_ok(self) -> EvidenceRef:
        if self.captured_to < self.captured_from:
            raise ValueError("captured_to phải ≥ captured_from")
        return self


class DetectionEvent(_Strict):
    schema_: Literal["argus.detection_event.v1"] = Field(
        default="argus.detection_event.v1", alias="schema"
    )
    event_id: UUID
    edge_node: str = Field(min_length=1, max_length=64)
    seq: int = Field(ge=0)
    session_id: UUID
    room_id: UUID
    seat_id: UUID | None = None
    seat_label: str | None = Field(default=None, max_length=16)
    track_id: int | None = None
    candidate_id: UUID | None = None
    behavior: Behavior
    state: EventState
    ts_start: AwareDatetime
    ts_end: AwareDatetime | None = None
    confidence: Probability
    log_lr: float = Field(ge=-20.0, le=20.0)
    p_candidate: Probability | None = None
    features: dict[str, Any] = Field(default_factory=dict)
    evidence: list[EvidenceRef] = Field(default_factory=list, max_length=16)
    model_versions: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _times_ok(self) -> DetectionEvent:
        if self.ts_end is not None and self.ts_end < self.ts_start:
            raise ValueError("ts_end phải ≥ ts_start")
        if self.state is EventState.ENDED and self.ts_end is None:
            raise ValueError("Sự kiện ENDED phải có ts_end")
        return self

    @field_validator("features")
    @classmethod
    def _features_small(cls, v: dict[str, Any]) -> dict[str, Any]:
        if len(v) > 64:
            raise ValueError("features quá lớn (tối đa 64 khóa)")
        return v


class EventBatch(_Strict):
    edge_node: str = Field(min_length=1, max_length=64)
    sent_at: AwareDatetime
    events: list[DetectionEvent] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def _same_edge(self) -> EventBatch:
        if any(e.edge_node != self.edge_node for e in self.events):
            raise ValueError("Mọi sự kiện trong lô phải cùng edge_node")
        return self


class CameraHealth(_Strict):
    camera_id: str
    fps: float = Field(ge=0)
    status: Literal["OK", "DEGRADED", "OFFLINE", "TAMPERED"]
    latency_ms: float | None = None


class EdgeHeartbeat(_Strict):
    edge_node: str
    version: str
    at: AwareDatetime
    mode: Literal["NORMAL", "DEGRADED"]
    execution_provider: str
    queue_depth: int = Field(ge=0)
    cameras: list[CameraHealth] = Field(default_factory=list)
    gpu_util: float | None = None
    notes: str | None = Field(default=None, max_length=500)


class SignalMinute(_Strict):
    """Tổng hợp theo phút của một thí sinh — Core chỉ lưu mức tổng hợp này (Phần IV.6)."""

    session_id: UUID
    candidate_id: UUID
    minute: datetime
    present_ratio: Probability
    attention_off_ratio: Probability
    max_p: Probability
    events: int = Field(ge=0)
