"""Kiểm thử gói vô tuyến bằng mô phỏng (tất định theo seed)."""

from __future__ import annotations

import json

import numpy as np
import pytest
from argus_rf import PathLoss, RfTracker, SensorReport, fit_pathloss, locate, parse_line
from argus_rf.sim import RfScene, SimDevice, corner_sensors

SEATS = [
    (f"{chr(65 + r)}{c + 1}", 1.0 + 1.2 * c, 1.5 + 1.1 * r) for r in range(5) for c in range(6)
]
BOUNDS = (0.0, 0.0, 8.0, 7.0)


# ── Giao thức ──
def test_parse_report_and_reject_malformed() -> None:
    good = {
        "v": 1,
        "type": "rf",
        "sensor": "rf-01",
        "t": 1234,
        "salted": True,
        "drop": 2,
        "obs": [
            {"k": "b", "id": "0123456789abcdef", "r": -67.3, "rm": -60, "n": 5, "c": 76, "ra": 1},
            {"k": "w", "id": "fedcba9876543210", "r": -80.0, "rm": -78, "n": 1, "ch": 6, "ra": 1},
            {"k": "b", "id": "AA:BB:CC:DD:EE:FF", "r": -50, "rm": -50, "n": 1},  # MAC thô ⇒ bị loại
            {"k": "x", "id": "0123456789abcdef", "r": -50, "rm": -50, "n": 1},
            {"k": "b", "id": "0123456789abcdee", "r": "loud", "rm": -50, "n": 1},
        ],
    }
    rep = parse_line(json.dumps(good))
    assert isinstance(rep, SensorReport) and rep.sensor == "rf-01" and rep.dropped == 2
    assert [o.id for o in rep.obs] == ["0123456789abcdef", "fedcba9876543210"]
    assert rep.obs[0].device_class == "personal" and rep.obs[1].device_class == "wifi_client"
    assert parse_line('{"v":1,"type":"hello","sensor":"rf-02","fw":"0.1.0"}') == {
        "type": "hello",
        "sensor": "rf-02",
        "fw": "0.1.0",
        "salted": False,
    }
    for bad in (
        "",
        "not json",
        "[1,2]",
        '{"v":2,"sensor":"x"}',
        '{"v":1,"type":"rf","sensor":"x","obs":5}',
        "x" * 20_000,
    ):
        assert parse_line(bad) is None, bad


# ── Mô hình suy hao & định vị ──
def test_fit_pathloss_recovers_parameters() -> None:
    rng = np.random.default_rng(0)
    truth = PathLoss(-62.0, 2.6, height_m=0.8)
    d = rng.uniform(0.5, 9.0, 400)
    r = truth.rssi(d) + rng.normal(0, 3.0, len(d))
    fit = fit_pathloss(d, r, height_m=0.8)
    assert fit.p0_dbm == pytest.approx(-62.0, abs=0.8)
    assert fit.n == pytest.approx(2.6, abs=0.15)
    assert fit.sigma_db == pytest.approx(3.0, abs=0.4)
    assert float(truth.distance(truth.rssi(4.0))) == pytest.approx(4.0, abs=1e-6)


def test_locate_noise_free_with_unknown_power() -> None:
    sensors = corner_sensors()
    model = PathLoss()
    for x, y, offset in ((2.0, 3.0, 0.0), (6.2, 1.4, -8.0), (4.0, 5.5, 5.0)):
        rssi = {
            s: float(model.rssi(np.hypot(x - sx, y - sy))) + offset
            for s, (sx, sy) in sensors.items()
        }
        fix = locate(sensors, rssi, model, BOUNDS)
        assert fix is not None and fix.sensors == 4
        assert np.hypot(fix.x - x, fix.y - y) < 0.05, (x, y, offset, fix)
    assert locate(sensors, {"rf-01": -60.0, "rf-02": -70.0}, model) is None  # < 3 cảm biến


def _run(
    tracker: RfTracker,
    scene: RfScene,
    t0: float,
    t1: float,
    rng: np.random.Generator,
    *,
    baseline_until: float | None = None,
) -> list:
    found = []
    for t in np.arange(t0, t1, 1.0):
        if baseline_until is not None:
            tracker.set_baseline_phase(t < baseline_until, float(t))
        for rep in scene.reports(float(t), rng):
            tracker.ingest(rep, float(t))
        found += tracker.step(float(t))
    return found


# ── Theo dõi & quyết định ──
def test_phone_near_seat_is_flagged_with_seat_neighbourhood() -> None:
    rng = np.random.default_rng(1)
    sensors = corner_sensors()
    target = next(s for s in SEATS if s[0] == "C3")
    phone = SimDevice(target[1], target[2], name="phone", body_loss_db=4.0)
    tr = RfTracker(sensors, PathLoss(), SEATS, bounds=BOUNDS)
    found = _run(tr, RfScene(sensors, [phone]), 0, 120, rng)
    dev = [f for f in found if f.kind == "device"]
    assert dev, "thiết bị bền vững phải được báo"
    first = dev[0]
    assert first.start_s == 0.0 and first.end_s >= 60.0  # chỉ báo sau khi đủ thời gian bền vững
    assert first.device_class == "personal"
    assert "C3" in [s for s, _ in first.candidates]
    assert first.xy is not None and np.hypot(first.xy[0] - target[1], first.xy[1] - target[2]) < 1.5


def test_baseline_and_ignore_zone_suppress_alerts() -> None:
    rng = np.random.default_rng(2)
    sensors = corner_sensors()
    projector = SimDevice(4.0, 0.5, company=0x0006, name="projector")  # có sẵn trước giờ thi
    dropped_phone = SimDevice(7.2, 0.6, name="phone-in-box")  # điện thoại nộp ở bàn đầu phòng
    tr = RfTracker(sensors, PathLoss(), SEATS, bounds=BOUNDS, ignore_zones=[(6.0, 0.0, 8.0, 1.4)])
    scene = RfScene(sensors, [projector])
    _run(tr, scene, 0, 240, rng, baseline_until=240)  # 4 phút nền
    tr.set_baseline_phase(False, 240.0)
    scene.devices.append(dropped_phone)
    found = _run(tr, scene, 240, 420, rng, baseline_until=None)
    assert [f for f in found if f.kind == "device"] == []


def test_activity_surge_detects_rotating_macs() -> None:
    rng = np.random.default_rng(3)
    sensors = corner_sensors()
    quiet = [SimDevice(4.0, 0.5, company=0x0006, name="pc")]
    tr = RfTracker(sensors, PathLoss(), SEATS, bounds=BOUNDS)
    scene = RfScene(sensors, quiet)
    _run(tr, scene, 0, 300, rng, baseline_until=300)
    tr.set_baseline_phase(False, 300.0)
    # 6 điện thoại quét Wi-Fi với MAC ngẫu nhiên đổi mỗi 20 s — từng định danh không đủ bền vững
    scene.devices += [
        SimDevice(1.0 + i, 3.0, kind="w", company=None, rotate_s=20.0, adv_per_s=1.0, name=f"p{i}")
        for i in range(6)
    ]
    found = _run(tr, scene, 300, 480, rng)
    surges = [f for f in found if f.kind == "surge"]
    assert len(surges) == 1 and surges[0].features["ids_per_min"] > surges[0].features["threshold"]
    assert [
        f for f in found if f.kind == "device"
    ] == []  # MAC xoay vòng ⇒ không có thiết bị bền vững


def test_unknown_sensor_reports_are_ignored() -> None:
    tr = RfTracker(corner_sensors(), PathLoss(), SEATS)
    rep = parse_line(
        json.dumps(
            {
                "v": 1,
                "type": "rf",
                "sensor": "rogue",
                "obs": [{"k": "b", "id": "0123456789abcdef", "r": -50, "rm": -50, "n": 3}],
            }
        )
    )
    assert isinstance(rep, SensorReport)
    tr.ingest(rep, 0.0)
    assert tr.tracks == {}
