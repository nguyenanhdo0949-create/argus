import cv2
import numpy as np
from argus_vision.health import CameraHealthMonitor
from argus_vision.roi import RoiScheduler, roi_for
from synth import make_person

RNG = np.random.default_rng(7)
SCENE = cv2.GaussianBlur((RNG.random((360, 640)) * 255).astype(np.uint8), (0, 0), 3)
SCENE = cv2.cvtColor(cv2.normalize(SCENE, None, 0, 255, cv2.NORM_MINMAX), cv2.COLOR_GRAY2BGR)


def frame(shift: int = 0, noise: bool = True) -> np.ndarray:
    f = np.roll(SCENE, shift, axis=1) if shift else SCENE.copy()
    if noise:
        f = np.clip(f.astype(np.int16) + RNG.integers(-3, 4, f.shape), 0, 255).astype(np.uint8)
    return f


def warm(mon: CameraHealthMonitor, n: int = 120) -> float:
    t = 0.0
    for _ in range(n):
        r = mon.update(frame(), t)
        t += 0.1
    assert r.status == "OK" and mon.has_reference
    return t


def test_normal_scene_is_ok() -> None:
    mon = CameraHealthMonitor()
    warm(mon)


def test_covered_lens_is_occlusion() -> None:
    mon = CameraHealthMonitor()
    t = warm(mon)
    r = mon.update(np.full_like(SCENE, 8), t)
    assert r.status == "TAMPERED" and r.kind in ("occluded", "dark")


def test_rotated_camera_is_displacement() -> None:
    mon = CameraHealthMonitor()
    t = warm(mon)
    r = mon.update(frame(shift=60), t)
    assert r.status == "TAMPERED" and r.kind == "displaced"


def test_blur_is_defocus() -> None:
    mon = CameraHealthMonitor()
    t = warm(mon)
    r = mon.update(cv2.GaussianBlur(frame(), (0, 0), 6), t)
    assert r.kind == "defocus" and r.tamper >= 0.6


def test_frozen_stream_detected_after_3s() -> None:
    mon = CameraHealthMonitor()
    t = warm(mon)
    still = frame()
    statuses = []
    for i in range(40):
        statuses.append(mon.update(still, t + i * 0.1).kind)
    assert statuses[5] is None and statuses[-1] == "frozen"


def test_roi_scheduler_respects_budget_and_staleness() -> None:
    sch = RoiScheduler(budget=2, max_staleness_s=1.0, min_interval_s=0.1)
    keys = {f"s{i}": 0.0 for i in range(6)}
    keys["s5"] = 0.9
    seen: dict[str, list[float]] = {k: [] for k in keys}
    for f in range(60):
        ts = f / 10
        chosen = sch.select(ts, keys)
        assert len(chosen) <= 2
        for k in chosen:
            seen[k].append(ts)
    assert len(seen["s5"]) > len(seen["s0"])  # ghế đáng ngờ được soi dày hơn
    for k, times in seen.items():
        gaps = np.diff([0.0, *times, 6.0])
        assert gaps.max() <= 1.0 + 0.35, k  # không ghế nào bị bỏ quên quá hạn


def test_roi_box_covers_hands_and_is_square() -> None:
    p = make_person(300, 200, s=200)
    b = roi_for(p, None, 1920, 1080)
    assert b is not None and abs(b.w - b.h) < 1
    for i in (9, 10):
        assert b.contains(float(p.keypoints[i, 0]), float(p.keypoints[i, 1]))
