import math

import numpy as np
import pytest
from argus_vision.headpose import HeadBaseline, head_pose_from_keypoints
from argus_vision.yolo import COCO, decode_detect, decode_pose, letterbox, nms
from synth import make_person


def test_letterbox_roundtrip_maps_back_to_original_pixels() -> None:
    img = np.zeros((480, 960, 3), np.uint8)
    blob, r, (dx, dy) = letterbox(img, 640)
    assert blob.shape == (1, 3, 640, 640)
    assert r == pytest.approx(640 / 960)
    # điểm (480, 240) của ảnh gốc ↔ (dx + 480r, dy + 240r) trong không gian letterbox
    x, y = dx + 480 * r, dy + 240 * r
    assert ((x - dx) / r, (y - dy) / r) == pytest.approx((480, 240))
    assert dy == pytest.approx(160, abs=1)


def test_nms_keeps_best_and_drops_overlaps() -> None:
    boxes = np.array([[0, 0, 10, 10], [1, 1, 11, 11], [50, 50, 60, 60]], np.float32)
    scores = np.array([0.9, 0.8, 0.7], np.float32)
    assert nms(boxes, scores, 0.5) == [0, 2]


def test_decode_detect_per_class_nms_and_threshold() -> None:
    n, c = 5, len(COCO)
    raw = np.zeros((4 + c, n), np.float32)
    raw[:4, 0] = [100, 100, 40, 80]
    raw[4 + 67, 0] = 0.8  # cell phone
    raw[:4, 1] = [102, 101, 40, 80]
    raw[4 + 67, 1] = 0.6  # trùng lặp → bị NMS
    raw[:4, 2] = [100, 100, 40, 80]
    raw[4 + 0, 2] = 0.7  # person cùng vị trí — khác lớp nên được giữ
    raw[:4, 3] = [300, 300, 10, 10]
    raw[4 + 73, 3] = 0.2  # dưới ngưỡng
    out = decode_detect(raw, 0.3, 0.5, COCO)
    assert [(cls, round(s, 2)) for _, s, cls in out] == [(67, 0.8), (0, 0.7)]
    assert out[0][0].tolist() == [80, 60, 120, 140]


def test_decode_pose_reshapes_keypoints() -> None:
    raw = np.zeros((56, 3), np.float32)
    raw[:5, 0] = [50, 50, 20, 40, 0.9]
    raw[5:, 0] = np.arange(51)
    out = decode_pose(raw, 0.5, 0.5)
    assert len(out) == 1 and out[0][2].shape == (17, 3) and out[0][2][1, 0] == 3


@pytest.mark.parametrize("yaw", [-60.0, -35.0, -10.0, 0.0, 15.0, 40.0, 55.0])
def test_keypoint_yaw_recovers_ground_truth(yaw: float) -> None:
    pose = head_pose_from_keypoints(make_person(400, 300, s=400, yaw_deg=yaw))
    assert pose is not None and pose.frontal
    assert pose.yaw == pytest.approx(yaw, abs=3.0)
    assert math.copysign(1, pose.yaw) == math.copysign(1, yaw) or yaw == 0


def test_keypoint_pitch_down_is_negative() -> None:
    level = head_pose_from_keypoints(make_person(400, 300, s=400))
    down = head_pose_from_keypoints(make_person(400, 300, s=400, pitch_deg=-30))
    assert level is not None and down is not None
    assert level.pitch == pytest.approx(0, abs=2)
    assert down.pitch == pytest.approx(-30, abs=5)


def test_back_of_head_is_not_frontal() -> None:
    p = make_person(400, 300, s=400)
    p.keypoints[[0, 1, 2], 2] = 0.0
    pose = head_pose_from_keypoints(p)
    assert pose is not None and not pose.frontal


def test_baseline_learns_personal_neutral_and_resists_drift() -> None:
    bl = HeadBaseline(window_s=15)
    for i in range(40):  # thí sinh ngồi lệch tự nhiên 12° so với camera
        bl.update(
            i * 0.5,
            head_pose_from_keypoints(make_person(400, 300, s=400, yaw_deg=12 + (i % 3 - 1))),
        )
    assert bl.ready and bl.yaw0 == pytest.approx(12, abs=1.5)
    for i in range(40, 200):  # nhìn sang bên kéo dài — không được kéo đường cơ sở theo
        bl.update(i * 0.5, head_pose_from_keypoints(make_person(400, 300, s=400, yaw_deg=50)))
    assert bl.yaw0 == pytest.approx(12, abs=1.5)
    d = bl.delta(head_pose_from_keypoints(make_person(400, 300, s=400, yaw_deg=50)))
    assert d is not None and d[0] == pytest.approx(38, abs=3)
