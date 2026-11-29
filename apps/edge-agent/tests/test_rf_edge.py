"""Gateway vô tuyến tại Edge: muối theo ca, nền trước giờ thi, phát V18 đúng hợp đồng; rf-sim → rf-replay."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
from argus_contracts import Behavior, CameraConfig, EdgeSessionConfig, SeatConfig, default_policy
from argus_edge.cli import app
from argus_edge.events import to_event
from argus_edge.rf import RfGateway, build_tracker, finding_to_emission, parse_rect
from argus_rf import RfFinding
from argus_rf.sim import RfScene, SimDevice, corner_sensors
from typer.testing import CliRunner


def _config(start: datetime) -> EdgeSessionConfig:
    seats = [
        SeatConfig(
            seat_id=uuid.uuid4(),
            label=f"{chr(65 + r)}{c + 1}",
            row=r,
            col=c,
            x_m=1.0 + 1.2 * c,
            y_m=1.5 + 1.1 * r,
            candidate_id=uuid.uuid4(),
        )
        for r in range(5)
        for c in range(6)
    ]
    return EdgeSessionConfig(
        session_id=uuid.uuid4(),
        room_id=uuid.uuid4(),
        room_code="A101",
        starts_at=start,
        ends_at=start + timedelta(minutes=90),
        policy=default_policy(),
        seats=seats,
        cameras=[CameraConfig(camera_id="cam-1", source="file:x")],
    )


class _SimSource:
    """Nguồn dòng giả lập: mỗi lần lines() sinh báo cáo của giây hiện tại từ cảnh mô phỏng."""

    def __init__(self, scene: RfScene, clock: list[float], rng: np.random.Generator) -> None:
        self.scene, self.clock, self.rng, self.sent = scene, clock, rng, []

    def start(self) -> None:
        return None

    def stop(self) -> None:
        return None

    def send(self, line: str) -> None:
        self.sent.append(line)

    def lines(self) -> list[tuple[float, str]]:
        t = self.clock[0]
        out = (
            [(t, json.dumps({"v": 1, "type": "hello", "sensor": "rf-01", "fw": "0.1.0"}))]
            if t == self.clock[1]
            else []
        )
        for rep in self.scene.reports(t, self.rng):
            obs = [
                {
                    "k": o.kind,
                    "id": o.id,
                    "r": o.rssi,
                    "rm": o.rssi_max,
                    "n": o.n,
                    "c": o.company,
                    "ra": 0,
                }
                for o in rep.obs
            ]
            out.append(
                (
                    t,
                    json.dumps(
                        {
                            "v": 1,
                            "type": "rf",
                            "sensor": rep.sensor,
                            "t": 0,
                            "salted": True,
                            "obs": obs,
                        }
                    ),
                )
            )
        return out


def test_gateway_salt_baseline_and_seat_event() -> None:
    start = datetime(2026, 12, 15, 7, 30, tzinfo=UTC)
    cfg = _config(start)
    sensors = corner_sensors()
    c3 = next(s for s in cfg.seats if s.label == "C3")
    scene = RfScene(sensors, [SimDevice(4.0, 0.5, company=0x0006, name="pc")])
    t0 = start.timestamp() - 240
    clock = [t0, t0 + 5]  # [giờ hiện tại, thời điểm cảm biến khởi động lại]
    src = _SimSource(scene, clock, np.random.default_rng(4))
    got: list = []
    gw = RfGateway(
        None,
        cfg,
        [src],
        build_tracker(cfg, sensors, p0=-59.0, n=2.2, ignore=[]),
        sink=got.extend,
        clock=lambda: clock[0],
    )
    for s in gw.sources:  # như start() nhưng không mở luồng nền
        s.send(f'{{"cmd":"salt","v":"{gw.salt}"}}')
    for k in range(240 + 150):
        clock[0] = t0 + k
        if clock[0] >= start.timestamp() and len(scene.devices) == 1:
            scene.devices.append(SimDevice(c3.x_m, c3.y_m, name="phone", body_loss_db=4.0))
        got += gw.pump(clock[0])
    assert (
        len(gw.salt) == 64 and sum('"salt"' in s for s in src.sent) == 2
    )  # đầu ca + khi cảm biến chào lại
    assert gw.sensors_seen == {"rf-01": "0.1.0"}
    v18 = [e for e in got if e.behavior is Behavior.V18_RF_ANOMALY]
    assert v18, "điện thoại bật sau giờ thi phải được báo"
    assert all(e.ts_start >= start.timestamp() for e in v18)  # máy tính nền không bị báo
    first = v18[0]
    assert "C3" in str(first.features.get("near_seats", "")).split(",")
    ev = to_event(
        first,
        edge_node="edge-01",
        seq=1,
        session_id=cfg.session_id,
        room_id=cfg.room_id,
        model_versions={"rf": "argus-rf-0.1"},
    )
    assert ev.behavior is Behavior.V18_RF_ANOMALY and ev.features["source"] == "rf"


def test_finding_mapping_room_level_surge() -> None:
    cfg = _config(datetime.now(UTC))
    em = finding_to_emission(
        RfFinding("surge", 60.0, 180.0, 0.6, features={"ids_per_min": 18}), cfg
    )
    assert em.seat_id is None and em.features["rf_kind"] == "surge" and em.log_lr == 0.8
    seat = finding_to_emission(
        RfFinding(
            "device", 0.0, 90.0, 0.8, "abcd", "personal", "B2", [("B2", 0.4)], (2.2, 2.6), 1.1
        ),
        cfg,
    )
    assert (
        seat.seat_label == "B2"
        and seat.candidate_id is not None
        and seat.features["near_seats"] == "B2"
    )
    assert parse_rect("3,4,1,2") == (1.0, 2.0, 3.0, 4.0)


def test_cli_rf_sim_then_replay(tmp_path: Path) -> None:
    start = datetime(2026, 12, 15, 7, 30, tzinfo=UTC)
    (tmp_path / "cfg.json").write_text(_config(start).model_dump_json(), "utf-8")
    runner = CliRunner()
    r = runner.invoke(
        app,
        [
            "rf-sim",
            str(tmp_path / "cap.tsv"),
            "--config",
            str(tmp_path / "cfg.json"),
            "--phone-seat",
            "D4",
            "--minutes",
            "8",
        ],
    )
    assert r.exit_code == 0, r.output
    r = runner.invoke(
        app, ["rf-replay", str(tmp_path / "cap.tsv"), "--config", str(tmp_path / "cfg.json")]
    )
    assert r.exit_code == 0, r.output
    out = json.loads(r.output)
    dev = [e for e in out if e["features"]["rf_kind"] == "device"]
    assert dev and all(e["behavior"] == "V18_RF_ANOMALY" for e in out)
    assert "D4" in dev[0]["features"]["near_seats"].split(",")
