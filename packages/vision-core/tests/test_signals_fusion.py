import pytest
from argus_contracts import DEFAULT_BEHAVIOR_PARAMS, Behavior, BehaviorParams, EventState
from argus_vision.fusion import CandidateEvidence, event_llr, logit, sigmoid
from argus_vision.signals import BehaviorMachine, Cue

P = BehaviorParams(theta_on=0.6, theta_off=0.3, t_on=1.0, t_off=2.0, log_lr=3.0, half_life_s=600)


def run(
    m: BehaviorMachine, seq: list[tuple[float, float | None]], fps: float = 10.0, t0: float = 0.0
) -> list:
    out, t = [], t0
    for value, dur in seq:
        for _ in range(int(dur * fps)):
            e = m.update(t, None if value is None else Cue(value, {"v": value}))
            if e:
                out.append(e)
            t += 1 / fps
    return out


def test_short_spike_does_not_fire() -> None:
    m = BehaviorMachine(Behavior.V04_PHONE_USE, P)
    assert run(m, [(0.0, 2), (1.0, 0.7), (0.0, 3)]) == []


def test_sustained_signal_fires_once_with_true_onset_and_end() -> None:
    m = BehaviorMachine(Behavior.V04_PHONE_USE, P, update_every_s=5)
    ev = run(m, [(0.0, 2), (0.95, 12), (0.0, 5)])
    assert [e.state for e in ev] == [
        EventState.ACTIVE,
        EventState.UPDATED,
        EventState.UPDATED,
        EventState.ENDED,
    ]
    act, end = ev[0], ev[-1]
    assert 2.0 <= act.ts_start <= 2.5  # khởi phát thật (không phải lúc bật)
    assert act.episode == end.episode and act.confidence > 0.9
    assert end.ts_end is not None and 14.0 <= end.ts_end <= 14.6
    assert end.features["duration_s"] == pytest.approx(end.ts_end - act.ts_start, abs=0.01)


def test_hysteresis_rides_through_brief_dips() -> None:
    m = BehaviorMachine(Behavior.V04_PHONE_USE, P)
    ev = run(m, [(1.0, 3), (0.45, 1), (1.0, 3), (0.0, 4)])
    assert [e.state for e in ev] == [EventState.ACTIVE, EventState.ENDED]


def test_frame_rate_independence() -> None:
    a = run(BehaviorMachine(Behavior.V04_PHONE_USE, P), [(0.0, 1), (1.0, 3), (0.0, 4)], fps=5)
    b = run(BehaviorMachine(Behavior.V04_PHONE_USE, P), [(0.0, 1), (1.0, 3), (0.0, 4)], fps=30)
    assert [e.state for e in a] == [e.state for e in b]
    assert a[0].ts_start == pytest.approx(b[0].ts_start, abs=0.25)
    assert a[-1].ts_end == pytest.approx(b[-1].ts_end, abs=0.3)


def test_blindness_never_starts_but_closes_open_episode() -> None:
    m = BehaviorMachine(Behavior.V02_ABSENCE, P, stale_s=2.0)
    assert run(m, [(None, 10)]) == []
    ev = run(m, [(1.0, 3), (None, 8)], t0=20)
    assert [e.state for e in ev] == [EventState.ACTIVE, EventState.ENDED]


def test_force_end() -> None:
    m = BehaviorMachine(Behavior.V04_PHONE_USE, P)
    run(m, [(1.0, 3)])
    e = m.force_end(10.0)
    assert e is not None and e.state is EventState.ENDED and m.force_end(11.0) is None


def test_fusion_accumulates_decays_and_caps() -> None:
    ev = CandidateEvidence(base_rate=0.02)
    assert ev.p(0) == pytest.approx(0.02)
    llr = ev.add(0.0, EventState.ACTIVE, P, 0.9, "e1")
    assert llr == pytest.approx(event_llr(P, 0.9))
    assert ev.logit(0.0) == pytest.approx(logit(0.02) + llr)
    assert ev.logit(600.0) == pytest.approx(logit(0.02) + llr / 2, rel=1e-6)  # một chu kỳ bán rã
    for i in range(10):
        ev.add(1.0 + i, EventState.UPDATED, P, 0.9, "e1")
    assert len(ev.items) == 1 + 4  # tối đa 4 lần UPDATED cho một giai đoạn
    for i in range(40):
        ev.add(2.0, EventState.ACTIVE, P, 1.0, f"x{i}")
    assert ev.logit(2.0) == 12.0


def test_weak_cue_alone_stays_below_alert_but_repeats_cross_it() -> None:
    soft = DEFAULT_BEHAVIOR_PARAMS[Behavior.V08_LOOKING_AT_NEIGHBOR]
    ev = CandidateEvidence(base_rate=0.02)
    ev.add(0.0, EventState.ACTIVE, soft, 0.9, "a")
    assert ev.p(0.0) < 0.5
    for i in range(1, 4):
        ev.add(30.0 * i, EventState.ACTIVE, soft, 0.9, f"a{i}")
    assert ev.p(90.0) > 0.5
    assert sigmoid(logit(0.3)) == pytest.approx(0.3)
