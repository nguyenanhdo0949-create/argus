from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from argus_contracts import (
    BEHAVIOR_META,
    Behavior,
    BehaviorParams,
    DetectionEvent,
    EventBatch,
    EventState,
    ExamMode,
    default_policy,
)
from pydantic import ValidationError


def _event(**kw: object) -> DetectionEvent:
    base: dict[str, object] = {
        "event_id": uuid4(),
        "edge_node": "edge-a101",
        "seq": 1,
        "session_id": uuid4(),
        "room_id": uuid4(),
        "behavior": Behavior.V04_PHONE_USE,
        "state": EventState.ACTIVE,
        "ts_start": datetime.now(UTC),
        "confidence": 0.9,
        "log_lr": 2.3,
    }
    base.update(kw)
    return DetectionEvent.model_validate(base)


def test_every_behavior_has_metadata() -> None:
    assert set(BEHAVIOR_META) == set(Behavior)


def test_event_roundtrip_uses_schema_alias() -> None:
    ev = _event()
    dumped = ev.model_dump(mode="json", by_alias=True)
    assert dumped["schema"] == "argus.detection_event.v1"
    assert DetectionEvent.model_validate(dumped) == ev


def test_ended_event_requires_end_time() -> None:
    with pytest.raises(ValidationError):
        _event(state=EventState.ENDED)


def test_end_before_start_rejected() -> None:
    now = datetime.now(UTC)
    with pytest.raises(ValidationError):
        _event(ts_start=now, ts_end=now - timedelta(seconds=1), state=EventState.ENDED)


def test_naive_datetime_rejected() -> None:
    with pytest.raises(ValidationError):
        _event(ts_start=datetime(2026, 12, 1, 8, 0, 0))


def test_batch_must_be_single_edge() -> None:
    with pytest.raises(ValidationError):
        EventBatch(edge_node="a", sent_at=datetime.now(UTC), events=[_event(edge_node="b")])


def test_hysteresis_invariant() -> None:
    with pytest.raises(ValidationError):
        BehaviorParams(theta_on=0.4, theta_off=0.5)


def test_default_policy_disables_modes_not_supported() -> None:
    hall = default_policy(ExamMode.HALL)
    assert hall.params(Behavior.V13_DIGITAL_VIOLATION).enabled is False
    cbt = default_policy(ExamMode.CBT)
    assert cbt.params(Behavior.V13_DIGITAL_VIOLATION).enabled is True
    assert "laptop" in cbt.allowed_objects
    assert "laptop" not in hall.allowed_objects
