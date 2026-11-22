from datetime import UTC, datetime, timedelta

import pytest
from argus_api.domain.incidents import max_severity, priority, should_merge
from argus_api.domain.state_machines import (
    INCIDENT_ACTIONS,
    SESSION_ACTIONS,
    allowed_pairs,
    next_incident_status,
    next_session_status,
)
from argus_api.errors import InvalidTransition
from argus_contracts import IncidentStatus, SessionStatus, Severity


def test_session_happy_path() -> None:
    s = SessionStatus.DRAFT
    for action in [
        "schedule",
        "open_checkin",
        "start",
        "pause",
        "resume",
        "end",
        "seal",
        "archive",
    ]:
        s = next_session_status(s, action)
    assert s is SessionStatus.ARCHIVED


@pytest.mark.parametrize(
    ("status", "action"),
    [
        (SessionStatus.DRAFT, "start"),
        (SessionStatus.ENDED, "start"),
        (SessionStatus.IN_PROGRESS, "seal"),
        (SessionStatus.SEALED, "cancel"),
        (SessionStatus.ARCHIVED, "resume"),
    ],
)
def test_session_invalid_transitions(status: SessionStatus, action: str) -> None:
    with pytest.raises(InvalidTransition):
        next_session_status(status, action)


def test_incident_cannot_be_decided_before_confirmation() -> None:
    with pytest.raises(InvalidTransition):
        next_incident_status(IncidentStatus.OPEN, "decide")
    assert next_incident_status(IncidentStatus.CONFIRMED, "decide") is IncidentStatus.DECIDED


def test_allowed_pairs_cover_all_actions() -> None:
    pairs = allowed_pairs(INCIDENT_ACTIONS)
    assert ("OPEN", "ACKNOWLEDGED") in pairs
    assert ("CLOSED", "OPEN") not in pairs
    assert len(allowed_pairs(SESSION_ACTIONS)) >= 10


def test_priority_prefers_severe_fresh_and_does_not_starve_old() -> None:
    now = datetime.now(UTC)
    crit = priority(Severity.CRITICAL, 0.9, now, now)
    low = priority(Severity.LOW, 0.9, now, now)
    assert crit > low
    old_low = priority(Severity.LOW, 0.2, now - timedelta(minutes=10), now)
    fresh_low = priority(Severity.LOW, 0.2, now, now)
    assert old_low > fresh_low  # thưởng chờ chống "bỏ đói"


def test_max_severity_and_merge_window() -> None:
    assert max_severity(["V08_LOOKING_AT_NEIGHBOR", "V04_PHONE_USE"]) is Severity.CRITICAL
    t0 = datetime.now(UTC)
    assert should_merge(t0, t0 + timedelta(seconds=20), 30)
    assert not should_merge(t0, t0 + timedelta(seconds=31), 30)
