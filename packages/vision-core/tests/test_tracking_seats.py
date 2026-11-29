import uuid

from argus_contracts import CameraConfig, SeatConfig
from argus_vision.seats import SeatBinder, SeatLayout
from argus_vision.tracking import ByteTracker, iou_matrix
from argus_vision.types import Box
from synth import H_TOPDOWN, make_person, seat_to_head


def test_iou_matrix() -> None:
    m = iou_matrix([Box(0, 0, 10, 10)], [Box(0, 0, 10, 10), Box(5, 0, 15, 10), Box(20, 20, 30, 30)])
    assert m[0].round(3).tolist() == [1.0, 0.333, 0.0]


def test_tracker_keeps_ids_through_motion_and_short_occlusion() -> None:
    tr = ByteTracker(n_init=2)
    ids: list[set[int]] = []
    for f in range(30):
        ts = f / 10
        people = [make_person(200 + 2 * f, 300), make_person(600 - 2 * f, 300)]
        if 10 <= f < 14:
            people = people[:1]  # người thứ hai bị che 0,4 s
        if 14 <= f < 16:
            people[1].score = 0.3  # xuất hiện lại với điểm thấp (bị che một phần)
        ids.append({t.id for t in tr.update(people, ts)})
    assert ids[0] == {1, 2}
    assert ids[-1] == {1, 2}
    # Đúng ngữ nghĩa ByteTrack: phát hiện điểm thấp KHÔNG hồi sinh track đã LOST (tránh bám nhầm)…
    assert ids[15] == {1}
    # …nhưng phát hiện điểm cao kế tiếp nối lại ĐÚNG track cũ (không sinh ID mới)
    assert ids[16] == {1, 2}


def test_tracker_drops_one_frame_false_positive() -> None:
    tr = ByteTracker(n_init=3)
    tr.update([make_person(200, 300)], 0.0)
    tr.update([make_person(200, 300), make_person(700, 300)], 0.1)
    out = tr.update([make_person(200, 300)], 0.2)
    assert [t.id for t in out] == [1]
    assert all(t.id != 2 for t in tr.tracks)


def _layout() -> tuple[SeatLayout, list[SeatConfig]]:
    seats = [
        SeatConfig(
            seat_id=uuid.uuid4(),
            label=f"A{c + 1}",
            row=0,
            col=c,
            x_m=1.0 + 1.2 * c,
            y_m=1.0,
            candidate_id=uuid.uuid4(),
        )
        for c in range(3)
    ] + [SeatConfig(seat_id=uuid.uuid4(), label="Z9", row=5, col=9, x_m=40.0, y_m=40.0)]
    cam = CameraConfig(camera_id="c", source="file:x", homography=H_TOPDOWN)
    return SeatLayout.from_config(seats, cam, (800, 600)), seats


def test_layout_projects_seats_and_neighbors() -> None:
    lay, seats = _layout()
    assert len(lay.seats) == 3  # ghế Z9 nằm ngoài khung hình
    a1 = lay.seats[str(seats[0].seat_id)]
    assert a1.img_xy == (200.0, 150.0)
    assert lay.seats[str(seats[1].seat_id)].neighbors == [
        str(seats[0].seat_id),
        str(seats[2].seat_id),
    ]
    assert abs(lay.spacing_m - 1.2) < 1e-9


def test_binder_assigns_optimally_with_hysteresis_and_intruders() -> None:
    lay, seats = _layout()
    binder = SeatBinder(lay, switch_s=1.0, release_s=2.0)
    tr = ByteTracker(n_init=1)
    heads = [seat_to_head(s.x_m, s.y_m) for s in seats[:3]]
    for f in range(5):
        b = binder.update(tr.update([make_person(*h) for h in heads], f * 0.2), f * 0.2)
    assert len(b.seat_to_track) == 3 and not b.intruders
    first = dict(b.seat_to_track)
    # Người thứ tư ngồi sát ghế A2 (thi hộ/nhắc bài) → người thừa của A2, gán ghế không đổi
    x, y = seat_to_head(seats[1].x_m + 0.35, seats[1].y_m)
    for f in range(5, 12):
        b = binder.update(
            tr.update([make_person(*h) for h in heads] + [make_person(x, y)], f * 0.2), f * 0.2
        )
    assert b.seat_to_track == first
    assert list(b.intruders) == [str(seats[1].seat_id)]
    # A3 rời ghế: giữ gán trong release_s rồi mới nhả
    for f in range(12, 30):
        b = binder.update(tr.update([make_person(*h) for h in heads[:2]], f * 0.2), f * 0.2)
    assert str(seats[2].seat_id) not in b.seat_to_track


def test_uncalibrated_camera_uses_virtual_seats() -> None:
    cam = CameraConfig(camera_id="c", source="file:x")
    lay = SeatLayout.from_config([], cam, (800, 600))
    binder = SeatBinder(lay)
    tr = ByteTracker(n_init=1)
    b = binder.update(tr.update([make_person(200, 300), make_person(330, 300)], 0.0), 0.0)
    assert set(b.seat_to_track) == {"T1", "T2"}
    assert lay.seats["T1"].neighbors == ["T2"] and lay.seats["T1"].virtual
