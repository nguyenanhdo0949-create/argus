from argus_contracts import Behavior, EventState, ExamMode, default_policy
from argus_vision.cues import ObjectHit, SeatView, head_point, object_hits, seat_cues
from argus_vision.headpose import head_pose_from_keypoints
from argus_vision.health import HealthReading
from argus_vision.pipeline import CameraObservation, RoomAnalyzer, SeatObservation
from argus_vision.signals import Cue
from argus_vision.types import Box
from synth import make_person, session_config

POLICY = default_policy(ExamMode.HALL)


def view(
    key: str,
    x: float,
    yaw: float = 0.0,
    pitch: float = 0.0,
    neighbors: list[str] | None = None,
    wrists=None,
) -> SeatView:
    p = make_person(x, 300, s=300, yaw_deg=yaw, pitch_deg=pitch, wrists=wrists)
    pose = head_pose_from_keypoints(p)
    assert pose is not None
    return SeatView(
        key=key,
        label=key,
        person=p,
        pose=pose,
        delta=(pose.yaw, pose.pitch),
        shoulder_w=120.0,
        head_xy=head_point(p),
        neighbors=neighbors or [],
    )


def test_v08_only_when_turned_toward_an_occupied_neighbor() -> None:
    left = view("A1", 200)
    me_left = view("A2", 600, yaw=-40, neighbors=["A1", "A3"])
    me_right = view("A2", 600, yaw=40, neighbors=["A1", "A3"])
    others = {"A1": left, "A3": SeatView("A3", "A3", None)}
    c1 = seat_cues(me_left, others, POLICY)[Behavior.V08_LOOKING_AT_NEIGHBOR]
    c2 = seat_cues(me_right, others, POLICY)[Behavior.V08_LOOKING_AT_NEIGHBOR]
    assert c1 is not None and c1.score > 0.85 and c1.features["toward"] == "A1"
    assert c2 is not None and c2.score < 0.05  # bên phải là ghế trống


def test_v08_suppressed_when_looking_up() -> None:
    others = {"A1": view("A1", 200)}
    up = seat_cues(view("A2", 600, yaw=-40, pitch=20, neighbors=["A1"]), others, POLICY)[
        Behavior.V08_LOOKING_AT_NEIGHBOR
    ]
    assert up is not None and up.score < 0.35


def test_v09_mutual_facing() -> None:
    a = view("A1", 200, yaw=35, neighbors=["A2"])
    b = view("A2", 600, yaw=-35, neighbors=["A1"])
    c = seat_cues(a, {"A2": b}, POLICY)[Behavior.V09_TALKING]
    assert c is not None and c.score >= 0.7 and c.features["mutual_facing"]


def test_v10_hands_meet_between_neighbors() -> None:
    a = view("A1", 200, neighbors=["A2"], wrists=((380, 420), (150, 450)))
    b = view("A2", 600, neighbors=["A1"], wrists=((420, 425), (650, 450)))
    c = seat_cues(a, {"A2": b}, POLICY)[Behavior.V10_PASSING_OBJECT]
    assert c is not None and c.score == 0.9
    far = seat_cues(view("A1", 200, neighbors=["A2"]), {"A2": view("A2", 600)}, POLICY)[
        Behavior.V10_PASSING_OBJECT
    ]
    assert far is not None and far.score == 0.0


def test_v03_seated_intruder_vs_standing_staff() -> None:
    v = view("A1", 300)
    v.intruders = [(make_person(380, 300), False)]
    c = seat_cues(v, {}, POLICY)[Behavior.V03_EXTRA_PERSON]
    assert c is not None and c.score == 1.0
    v.intruders = [(make_person(380, 250), True)]
    c = seat_cues(v, {}, POLICY)[Behavior.V03_EXTRA_PERSON]
    assert c is not None and c.score == 0.3


def test_objects_map_to_behaviors_and_respect_allowed_list() -> None:
    v = view("A1", 300)
    assert v.person is not None
    wx, wy = v.person.keypoints[9, :2]
    v.objects = object_hits(
        [
            ("phone", 0.7, Box(wx - 10, wy - 20, wx + 10, wy + 5)),
            ("book", 0.6, Box(100, 500, 200, 560)),
            ("pen", 0.9, Box(0, 0, 5, 5)),
        ],
        v.person,
    )
    cues = seat_cues(v, {}, POLICY)
    phone = cues[Behavior.V04_PHONE_USE]
    notes = cues[Behavior.V07_NOTES]
    assert phone is not None and phone.score > 0.9 and phone.features["in_hand"]
    assert notes is not None and abs(notes.score - 0.85) < 1e-9  # sách ngoài tay: 0.85 × độ mạnh
    cbt = default_policy(ExamMode.CBT)
    v.objects = [ObjectHit("laptop", 0.9, Box(0, 0, 10, 10), True, False)]
    c = seat_cues(v, {}, cbt)[Behavior.V04_PHONE_USE]
    assert c is not None and c.score == 0.0


def obs(ts: float, seats: dict[str, SeatObservation], tamper: float = 0.0) -> CameraObservation:
    st = "TAMPERED" if tamper >= 0.6 else "OK"
    return CameraObservation(
        "cam-1",
        ts,
        HealthReading(st, tamper, "occluded" if tamper else None, {}),
        seats,
        blind=tamper >= 0.6,
    )


def test_absence_requires_arming_and_honours_permitted_absence() -> None:
    cfg = session_config()
    a1, a2 = (str(s.seat_id) for s in cfg.seats[:2])
    room = RoomAnalyzer(cfg)
    t0 = cfg.starts_at.timestamp() + 600
    events = []
    for i in range(400):  # 40 s: A1 ngồi 15 s rồi bỏ đi; A2 chưa từng đến
        ts = t0 + i * 0.1
        present = i < 150
        seats = {
            a1: SeatObservation(a1, present, 1 if present else None, {}),
            a2: SeatObservation(a2, False, None, {}),
        }
        events += room.observe(obs(ts, seats))
    v02 = [e for e in events if e.behavior is Behavior.V02_ABSENCE]
    assert [e.state for e in v02] == [EventState.ACTIVE, EventState.UPDATED]
    assert v02[0].seat_key == a1 and v02[0].candidate_id == cfg.seats[0].candidate_id
    assert v02[0].p_candidate is not None and v02[0].features["phase"] == "WORKING"

    room2 = RoomAnalyzer(cfg)
    room2.set_state("IN_PROGRESS", {cfg.seats[0].seat_assignment_id}, set())
    ev2 = []
    for i in range(400):
        ts = t0 + i * 0.1
        ev2 += room2.observe(obs(ts, {a1: SeatObservation(a1, i < 150, None, {})}))
    assert not [e for e in ev2 if e.behavior is Behavior.V02_ABSENCE]


def test_camera_tamper_is_room_level_and_blinds_seats() -> None:
    cfg = session_config()
    a1 = str(cfg.seats[0].seat_id)
    room = RoomAnalyzer(cfg)
    t0 = cfg.starts_at.timestamp() + 600
    events = []
    for i in range(200):
        ts = t0 + i * 0.1
        if i < 120:
            events += room.observe(obs(ts, {a1: SeatObservation(a1, True, 1, {})}))
        else:
            events += room.observe(obs(ts, {}, tamper=0.9))
    v16 = [e for e in events if e.behavior is Behavior.V16_CAMERA_TAMPER]
    assert (
        v16
        and v16[0].state is EventState.ACTIVE
        and v16[0].seat_id is None
        and v16[0].candidate_id is None
    )
    assert v16[0].features["camera_id"] == "cam-1"
    assert not [e for e in events if e.behavior is Behavior.V02_ABSENCE]  # mù không phải vắng


def test_phase_suppression_during_distribution() -> None:
    cfg = session_config(start_offset_min=0)
    a1 = str(cfg.seats[0].seat_id)
    room = RoomAnalyzer(cfg)
    t0 = cfg.starts_at.timestamp() + 5
    events = []
    for i in range(50):
        so = SeatObservation(a1, True, 1, {Behavior.V10_PASSING_OBJECT: Cue(0.95)})
        events += room.observe(obs(t0 + i * 0.1, {a1: so}))
    assert not events


def test_repeated_soft_episodes_raise_candidate_probability() -> None:
    cfg = session_config()
    a1 = str(cfg.seats[0].seat_id)
    room = RoomAnalyzer(cfg)
    t = cfg.starts_at.timestamp() + 600
    ps = []
    for _ in range(4):
        for _k in range(60):  # 6 s nhìn sang
            em = room.observe(
                obs(
                    t,
                    {
                        a1: SeatObservation(
                            a1, True, 1, {Behavior.V08_LOOKING_AT_NEIGHBOR: Cue(0.95)}
                        )
                    },
                )
            )
            ps += [e.p_candidate for e in em if e.state is EventState.ACTIVE]
            t += 0.1
        for _k in range(100):
            room.observe(
                obs(
                    t,
                    {
                        a1: SeatObservation(
                            a1, True, 1, {Behavior.V08_LOOKING_AT_NEIGHBOR: Cue(0.0)}
                        )
                    },
                )
            )
            t += 0.1
    assert len(ps) == 4 and ps == sorted(ps)
    assert ps[0] < 0.5 < ps[-1]


def test_identity_mismatch_needs_two_strikes() -> None:
    cfg = session_config()
    a1 = str(cfg.seats[0].seat_id)
    room = RoomAnalyzer(cfg)
    t = cfg.starts_at.timestamp() + 600
    room.observe(obs(t, {a1: SeatObservation(a1, True, 1, {})}))
    assert a1 in room.probe_keys(t)
    assert room.identity_result(a1, t, False, 0.1) == []
    assert a1 not in room.probe_keys(t + 1)
    ev = room.identity_result(a1, t + 25, False, 0.12)
    assert [e.behavior for e in ev] == [Behavior.V01_IDENTITY_MISMATCH] and ev[
        0
    ].state is EventState.ACTIVE
    assert ev[0].features["streak"] == 2


def test_minute_aggregates() -> None:
    cfg = session_config()
    a1 = str(cfg.seats[0].seat_id)
    room = RoomAnalyzer(cfg)
    t = (cfg.starts_at.timestamp() + 600) // 60 * 60
    for i in range(1300):
        so = SeatObservation(a1, i % 4 != 0, 1, {}, attention_off=(i % 10 == 0))
        room.observe(obs(t + i * 0.1, {a1: so}))
    rows = room.drain_minutes(flush=True)
    assert len(rows) == 3 and rows[0].candidate_id == cfg.seats[0].candidate_id
    assert abs(rows[0].present_ratio - 0.75) < 0.01
