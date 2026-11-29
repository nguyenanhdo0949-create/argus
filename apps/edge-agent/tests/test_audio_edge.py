"""Âm thanh tại Edge: phát hiện → RoomEmission → DetectionEvent đúng hợp đồng; luồng phân tích; CLI."""

from __future__ import annotations

import json
import threading
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from argus_audio import ArrayPose, AudioFinding, HallAudioMonitor, MicArray
from argus_audio.io import write_wav
from argus_audio.sim import add_noise, array_capture, talker
from argus_contracts import Behavior, CameraConfig, EdgeSessionConfig, SeatConfig, default_policy
from argus_edge.audio import AudioWorker, finding_to_emission, parse_array, parse_pose, parse_sector
from argus_edge.cli import app
from argus_edge.events import to_event
from typer.testing import CliRunner

SR = 16_000


def _config() -> EdgeSessionConfig:
    seats = [
        SeatConfig(
            seat_id=uuid.uuid4(),
            label=f"{chr(65 + r)}{c + 1}",
            row=r,
            col=c,
            x_m=1.0 + 1.5 * c,
            y_m=1.5 + 1.2 * r,
            candidate_id=uuid.uuid4(),
        )
        for r in range(4)
        for c in range(5)
    ]
    now = datetime.now(UTC)
    return EdgeSessionConfig(
        session_id=uuid.uuid4(),
        room_id=uuid.uuid4(),
        room_code="A101",
        starts_at=now - timedelta(minutes=5),
        ends_at=now + timedelta(minutes=85),
        policy=default_policy(),
        seats=seats,
        cameras=[CameraConfig(camera_id="cam-1", source="file:x")],
    )


def test_parsers() -> None:
    assert parse_array("circular:4:0.1").m == 4
    assert parse_array("linear:2:0.08").is_linear()
    assert parse_pose("4,0.3,90") == ArrayPose(4.0, 0.3, 90.0)
    assert parse_sector("-90,90") == (-90.0, 90.0) and parse_sector(None) is None


def test_finding_to_event_seat_room_and_remote() -> None:
    cfg = _config()
    c2 = next(s for s in cfg.seats if s.label == "C2")
    one = AudioFinding(
        "whisper",
        1000.0,
        1002.0,
        0.8,
        22.6,
        [("C2", 1.0)],
        {"unvoiced_ratio": 0.8, "vad": "energy-vad"},
    )
    em = finding_to_emission(one, config=cfg)
    assert (
        em.behavior is Behavior.V09_TALKING
        and em.seat_id == c2.seat_id
        and em.candidate_id == c2.candidate_id
    )
    ev = to_event(
        em,
        edge_node="edge-01",
        seq=1,
        session_id=cfg.session_id,
        room_id=cfg.room_id,
        model_versions={"audio": "argus-audio-0.1"},
    )
    assert (
        ev.seat_label == "C2" and ev.features["audio_kind"] == "whisper" and ev.ts_end is not None
    )

    wide = AudioFinding(
        "talking", 1000.0, 1003.0, 0.7, 10.0, [("C2", 1.0), ("B2", 3.0), ("D3", 5.0)]
    )
    room_level = finding_to_emission(wide, config=cfg)
    assert room_level.seat_id is None and room_level.features["beam_seats"] == "C2,B2,D3"

    cand = uuid.uuid4()
    remote = finding_to_emission(AudioFinding("second_voice", 5.0, 9.0, 0.9), candidate_id=cand)
    assert (
        remote.behavior is Behavior.V15_SECOND_VOICE
        and remote.candidate_id == cand
        and remote.log_lr == 2.0
    )


def _whisper_capture(cfg: EdgeSessionConfig, rng: np.random.Generator) -> np.ndarray:
    arr = MicArray.circular(4, 0.1)
    c2 = next(s for s in cfg.seats if s.label == "C2")
    sig = np.concatenate(
        [
            np.zeros(SR, np.float32),
            talker(2.0, voiced=False, rng=rng) * 0.2,
            np.zeros(2 * SR, np.float32),
        ]
    )
    cap = array_capture(
        sig,
        (c2.x_m, c2.y_m, 1.1),
        arr,
        center_xyz=(4.0, 0.3, 2.5),
        heading_deg=90.0,
        rt60=0.4,
        rng=rng,
    )
    return add_noise(cap, 30, rng, ref_power=float(np.mean(cap**2)))


class _FakeSource:
    def __init__(self, block: np.ndarray, t0: float) -> None:
        self.fs, self._block, self._t0, self.started, self.stopped = SR, block, t0, False, False

    def start(self) -> None:
        self.started = True

    def stop(self) -> None:
        self.stopped = True

    def read(self, n: int) -> tuple[np.ndarray, float] | None:
        if self._block is None:
            return None
        out, self._block = self._block[:, :n], None
        return out, self._t0


def test_audio_worker_emits_seat_event() -> None:
    cfg = _config()
    cap = _whisper_capture(cfg, np.random.default_rng(1))
    seats = [(s.label, s.x_m, s.y_m) for s in cfg.seats]
    rt = SimpleNamespace(stop=threading.Event(), config=cfg, agent=None)
    got: list = []

    def sink(ems: list) -> None:
        got.extend(ems)
        rt.stop.set()

    src = _FakeSource(cap, t0=1_700_000_000.0)
    worker = AudioWorker(
        rt,
        src,
        HallAudioMonitor(
            MicArray.circular(4, 0.1), ArrayPose(4.0, 0.3, 90.0), seats, sector=(-90, 90)
        ),
        block_s=cap.shape[1] / SR,
        sink=sink,
    )
    worker.start()
    rt.stop.wait(30)
    worker.close()
    assert src.started and src.stopped
    assert len(got) == 1
    em = got[0]
    assert em.behavior is Behavior.V09_TALKING and em.features["audio_kind"] == "whisper"
    assert "C2" in str(em.features["beam_seats"]).split(",")[:3]
    assert 1_700_000_000.5 < em.ts_start < 1_700_000_001.5


def test_cli_audio_replay_hall_and_remote(tmp_path: Path) -> None:
    rng = np.random.default_rng(2)
    cfg = _config()
    (tmp_path / "cfg.json").write_text(cfg.model_dump_json(), "utf-8")
    write_wav(tmp_path / "hall.wav", _whisper_capture(cfg, rng) * 20, SR)
    r = CliRunner().invoke(
        app, ["audio-replay", str(tmp_path / "hall.wav"), "--config", str(tmp_path / "cfg.json")]
    )
    assert r.exit_code == 0, r.output
    out = json.loads(r.output)
    assert len(out) == 1 and out[0]["kind"] == "whisper" and out[0]["behavior"] == "V09_TALKING"

    enroll = talker(9.0, f0=120, pause_p=0.0, rng=rng)
    exam = np.concatenate(
        [
            np.zeros(SR, np.float32),
            talker(5.0, f0=220, tract=0.85, pause_p=0.0, rng=rng),
            np.zeros(SR, np.float32),
        ]
    )
    write_wav(tmp_path / "enroll.wav", enroll, SR)
    write_wav(tmp_path / "exam.wav", add_noise(exam, 30, rng, ref_power=0.01), SR)
    # Thư mục không có Silero ⇒ VAD năng lượng (tất định với tín hiệu tổng hợp; Silero được kiểm bằng giọng TTS)
    env = {"ARGUS_EDGE_MODELS_DIR": str(tmp_path)}
    r = CliRunner().invoke(
        app,
        [
            "audio-replay",
            str(tmp_path / "exam.wav"),
            "--mode",
            "remote",
            "--enroll",
            str(tmp_path / "enroll.wav"),
        ],
        env=env,
    )
    assert r.exit_code == 0, r.output
    out = json.loads(r.output)
    assert [o["kind"] for o in out] == ["second_voice"] and out[0]["behavior"] == "V15_SECOND_VOICE"
