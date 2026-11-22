"""Bộ điều phối Edge Agent: cấu hình ca thi → luồng camera → phân tích phòng → hàng đợi → Core.

Luồng (thread) chạy song song:
  cam-* (đọc RTSP) · proc-* (suy luận từng camera) · uplink (gửi) · identity (xác thực 1:1)
  · evidence (cắt clip) · vòng chính (làm mới cấu hình/trạng thái ca, heartbeat, tổng hợp phút).
Mọi sự kiện đi qua SQLite trước khi gửi ⇒ tắt nguồn/mất mạng giữa chừng không mất dữ liệu.
"""

from __future__ import annotations

import contextlib
import json
import logging
import queue
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from argus_contracts import CameraConfig, EdgeHeartbeat, EdgeSessionConfig, EventState
from argus_contracts.events import CameraHealth
from argus_vision.identity import FaceProbe
from argus_vision.pipeline import (
    CameraObservation,
    CameraPipeline,
    Models,
    RoomAnalyzer,
    RoomEmission,
)
from argus_vision.runtime import active_provider

from argus_edge import __version__
from argus_edge.camera import LiveSource
from argus_edge.client import CoreClient, CoreRejected, CoreUnavailable
from argus_edge.events import to_event
from argus_edge.recorder import RingBuffer, write_clip, write_still
from argus_edge.settings import EdgeSettings
from argus_edge.store import Store
from argus_edge.uplink import Uplink

log = logging.getLogger(__name__)


@dataclass
class ClipJob:
    grp: str
    camera_id: str
    ts_start: float
    due: float
    caption: str
    box: tuple[float, float, float, float] | None
    followup: dict[str, Any]
    session_id: str


@dataclass
class CameraWorker:
    camera: CameraConfig
    source: LiveSource
    pipeline: CameraPipeline
    ring: RingBuffer
    thread: threading.Thread | None = None
    fps: float = 0.0
    latency_ms: float = 0.0
    status: str = "OK"
    boxes: dict[str, tuple[float, float, float, float]] = field(default_factory=dict)


class RoomRuntime:
    """Một phòng thi đang giám sát (một ca thi), với mọi camera của phòng."""

    def __init__(self, agent: EdgeAgent, config: EdgeSessionConfig) -> None:
        self.agent, self.config = agent, config
        self.analyzer = RoomAnalyzer(config)
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.workers: dict[str, CameraWorker] = {}
        self.audio = self._audio_worker() if agent.settings.audio_enabled else None
        self.rf = self._rf_gateway() if agent.settings.rf_enabled else None
        for cam in config.cameras:
            self.workers[cam.camera_id] = CameraWorker(
                camera=cam,
                source=LiveSource(agent.settings.source_overrides.get(cam.camera_id, cam.source), cam.camera_id),
                pipeline=CameraPipeline(cam, config, agent.models, roi_budget=agent.settings.roi_budget),
                ring=RingBuffer(agent.settings.clip_width, agent.settings.clip_fps, retain_s=agent.settings.clip_pre_s + agent.settings.clip_post_s + 15),
            )

    def _audio_worker(self) -> Any:
        from argus_audio import HallAudioMonitor

        from argus_edge.audio import AudioWorker, MicSource, parse_array, parse_pose, parse_sector

        st = self.agent.settings
        array = parse_array(st.audio_array)
        if array.m != st.audio_channels:
            raise ValueError(f"Mảng {st.audio_array} có {array.m} mic nhưng audio_channels={st.audio_channels}")
        seats = [(s.label, s.x_m, s.y_m) for s in self.config.seats]
        monitor = HallAudioMonitor(array, parse_pose(st.audio_pose), seats, sector=parse_sector(st.audio_sector))
        device = int(st.audio_device) if st.audio_device and st.audio_device.isdigit() else st.audio_device
        return AudioWorker(self, MicSource(device, st.audio_channels), monitor, block_s=st.audio_block_s)

    def _rf_gateway(self) -> Any:
        from argus_edge.rf import RfGateway, SerialSource, UdpSource, build_tracker, parse_xy

        st = self.agent.settings
        sensors = {k: parse_xy(v) for k, v in st.rf_sensors.items()}
        sources: list[Any] = [SerialSource(p) for p in st.rf_ports]
        if st.rf_udp_port:
            sources.append(UdpSource(st.rf_udp_port))
        tracker = build_tracker(self.config, sensors, p0=st.rf_p0_dbm, n=st.rf_path_loss_n, ignore=st.rf_ignore_zones)
        return RfGateway(self, self.config, sources, tracker)

    def start(self) -> None:
        if self.rf is not None:
            self.rf.start()
        if self.audio is not None:
            self.audio.start()
        for w in self.workers.values():
            w.source.start()
            w.thread = threading.Thread(target=self._loop, args=(w,), name=f"proc-{w.camera.camera_id[:8]}", daemon=True)
            w.thread.start()
        log.info("Bắt đầu giám sát phòng %s (ca %s) với %d camera", self.config.room_code, self.config.session_id, len(self.workers))

    def close(self) -> None:
        self.stop.set()
        if self.audio is not None:
            self.audio.close()
        if self.rf is not None:
            self.rf.close()
        for w in self.workers.values():
            w.source.stop()
            if w.thread:
                w.thread.join(timeout=5)
        with self.lock:
            ems = self.analyzer.close(time.time())
            rows = self.analyzer.drain_minutes(flush=True)
        self.agent.emit(self, ems)
        self.agent.queue_signals(rows)
        log.info("Kết thúc giám sát phòng %s", self.config.room_code)

    def _loop(self, w: CameraWorker) -> None:
        period = 1.0 / max(0.5, self.agent.settings.target_fps)
        last_seq, last_proc, n, t_fps = 0, 0.0, 0, time.monotonic()
        while not self.stop.is_set():
            got = w.source.latest(last_seq)
            if got is None or time.time() - last_proc < period:
                self.stop.wait(0.01)
                continue
            frame, ts, last_seq = got
            last_proc = time.time()
            try:
                with self.lock:
                    keys = self.analyzer.probe_keys(ts)
                obs = w.pipeline.process(frame, ts, keys)
                w.ring.push(frame, ts)
                self.on_observation(w, obs)
            except Exception:  # một khung lỗi không được dừng camera
                log.exception("Lỗi xử lý khung camera %s", w.camera.camera_id)
                continue
            w.latency_ms = obs.timings_ms.get("total", 0.0)
            w.status = "TAMPERED" if obs.health.status == "TAMPERED" else ("DEGRADED" if obs.health.status == "DEGRADED" or not w.source.connected else "OK")
            n += 1
            el = time.monotonic() - t_fps
            if el >= 5:
                w.fps, n, t_fps = n / el, 0, time.monotonic()

    def on_observation(self, w: CameraWorker, obs: CameraObservation) -> None:
        for o in obs.overlay:
            if o.get("seat"):
                w.boxes[o["seat"]] = tuple(o["box"])  # type: ignore[assignment]
        with self.lock:
            ems = self.analyzer.observe(obs)
            rows = self.analyzer.drain_minutes()
        self.agent.emit(self, ems, camera_hint=obs.camera_id)
        self.agent.queue_signals(rows)
        for key, probe in obs.probes:
            self.agent.identity_q_put(self, key, probe, obs.ts)


class EdgeAgent:
    def __init__(self, settings: EdgeSettings, client: CoreClient, store: Store, models: Models) -> None:
        self.settings, self.client, self.store, self.models = settings, client, store, models
        self.uplink = Uplink(client, store, settings.name, settings.batch_max)
        self.rooms: dict[str, RoomRuntime] = {}  # room_id → runtime
        self.stop = threading.Event()
        self._identity_q: queue.Queue[tuple[RoomRuntime, str, FaceProbe, float]] = queue.Queue(maxsize=32)
        self._clips: list[ClipJob] = []
        self._clips_lock = threading.Lock()
        self.provider = active_provider(models.pose.session)

    # ── phát sự kiện ─────────────────────────────────────────────
    def emit(self, rt: RoomRuntime, ems: list[RoomEmission], camera_hint: str | None = None) -> None:
        for em in ems:
            ev = to_event(em, edge_node=self.settings.name, seq=self.store.next_seq(), session_id=rt.config.session_id, room_id=rt.config.room_id, model_versions=self.models.versions)
            self.store.put("event", ev.model_dump(mode="json", by_alias=True), ref=str(ev.event_id))
            log.info("Sự kiện %s %s ghế=%s p=%.2f", em.behavior.value, em.state.value, em.seat_label or "-", em.p_candidate or 0.0)
            if em.state is EventState.ACTIVE and self.settings.evidence:
                self._schedule_clip(rt, em, camera_hint)

    def _schedule_clip(self, rt: RoomRuntime, em: RoomEmission, camera_hint: str | None) -> None:
        cam_id = em.camera_id or camera_hint or next(iter(rt.workers), None)
        if cam_id is None or cam_id not in rt.workers:
            return
        w = rt.workers[cam_id]
        followup = to_event(em, edge_node=self.settings.name, seq=0, session_id=rt.config.session_id, room_id=rt.config.room_id, model_versions=self.models.versions, state=EventState.UPDATED).model_dump(mode="json", by_alias=True)
        caption = f"{rt.config.room_code} | {em.seat_label or 'ROOM'} | {em.behavior.value[:3]} | cam {cam_id[:8]}"
        job = ClipJob(uuid.uuid4().hex, cam_id, em.ts_start, em.ts_start + self.settings.clip_post_s, caption, w.boxes.get(em.seat_label or ""), followup, str(rt.config.session_id))
        with self._clips_lock:
            self._clips.append(job)

    def queue_signals(self, rows: list[Any]) -> None:
        if rows:
            self.store.put("signals", {"rows": [r.model_dump(mode="json") for r in rows]})

    def identity_q_put(self, rt: RoomRuntime, key: str, probe: FaceProbe, ts: float) -> None:
        with contextlib.suppress(queue.Full):  # hàng đợi đầy: bỏ lần thăm dò này, lịch sẽ thử lại
            self._identity_q.put_nowait((rt, key, probe, ts))

    # ── các luồng nền ────────────────────────────────────────────
    def _uplink_loop(self) -> None:
        while not self.stop.is_set():
            self.uplink.run_once()
            self.stop.wait(self.settings.upload_interval_s if self.uplink.online else 5.0)

    def _identity_loop(self) -> None:
        while not self.stop.is_set():
            try:
                rt, key, probe, ts = self._identity_q.get(timeout=0.5)
            except queue.Empty:
                continue
            seat = rt.analyzer.seats.get(key)
            if seat is None or seat.seat_assignment_id is None:
                continue
            try:
                res = self.client.verify_face(str(rt.config.session_id), str(seat.seat_assignment_id), [float(x) for x in probe.embedding], probe.quality)
            except (CoreUnavailable, CoreRejected) as exc:
                log.warning("Không xác thực được ghế %s: %s", seat.label, exc)
                continue
            with rt.lock:
                ems = rt.analyzer.identity_result(key, ts, res.get("match"), res.get("score"))
            self.emit(rt, ems)

    def _evidence_loop(self) -> None:
        out_dir = self.settings.data_dir / "evidence"
        while not self.stop.is_set():
            now = time.time()
            with self._clips_lock:
                ready = [j for j in self._clips if j.due <= now]
                self._clips = [j for j in self._clips if j.due > now]
            for job in ready:
                rt = next((r for r in list(self.rooms.values()) if job.camera_id in r.workers), None)
                if rt is None:
                    continue
                w = rt.workers[job.camera_id]
                frames = w.ring.window(job.ts_start - self.settings.clip_pre_s, job.ts_start + self.settings.clip_post_s)
                try:
                    clip = write_clip(frames, out_dir, job.caption, job.box, w.ring.scale, self.settings.clip_fps)
                    onset = min(frames, key=lambda f: abs(f[0] - job.ts_start)) if frames else None
                    still = write_still(onset, out_dir, job.caption, job.box, w.ring.scale) if onset else None
                except Exception:
                    log.exception("Không ghi được clip bằng chứng")
                    continue
                for item, kind in ((still, "frame"), (clip, "clip")):
                    if item is None:
                        continue
                    self.store.add_evidence(
                        grp=job.grp,
                        path=item.path,
                        kind=kind,
                        content_type=item.mime,
                        sha256=item.sha256,
                        size=item.size,
                        session_id=job.session_id,
                        camera_id=job.camera_id,
                        captured_from=datetime.fromtimestamp(item.ts_from, UTC).isoformat(),
                        captured_to=datetime.fromtimestamp(item.ts_to, UTC).isoformat(),
                        followup=job.followup,
                    )
            self.stop.wait(0.5)

    # ── vòng chính ───────────────────────────────────────────────
    def _pick_sessions(self, configs: list[EdgeSessionConfig]) -> dict[str, EdgeSessionConfig]:
        now = datetime.now(UTC)
        chosen: dict[str, EdgeSessionConfig] = {}
        for c in configs:
            if not (c.starts_at - timedelta(minutes=30) <= now <= c.ends_at + timedelta(minutes=15)):
                continue
            cur = chosen.get(str(c.room_id))
            if cur is None or abs((c.starts_at - now).total_seconds()) < abs((cur.starts_at - now).total_seconds()):
                chosen[str(c.room_id)] = c
        return chosen

    def refresh_config(self) -> None:
        try:
            configs = self.client.config()
        except (CoreUnavailable, CoreRejected) as exc:
            log.warning("Không lấy được cấu hình (giữ nguyên ca đang chạy): %s", exc)
            return
        wanted = self._pick_sessions(configs)
        for room_id, rt in list(self.rooms.items()):
            w = wanted.get(room_id)
            if w is None or w.session_id != rt.config.session_id:
                rt.close()
                self.rooms.pop(room_id)
        for room_id, cfg in wanted.items():
            if room_id not in self.rooms:
                rt = RoomRuntime(self, cfg)
                self.rooms[room_id] = rt
                rt.start()

    def refresh_state(self) -> None:
        for rt in list(self.rooms.values()):
            try:
                st = self.client.session_state(str(rt.config.session_id))
            except (CoreUnavailable, CoreRejected):
                continue
            with rt.lock:
                rt.analyzer.set_state(st["status"], {uuid.UUID(x) for x in st["permitted_absences"]}, {uuid.UUID(x) for x in st["reverify_seat_assignments"]})

    def heartbeat(self) -> None:
        cams = [
            CameraHealth(camera_id=w.camera.camera_id, fps=round(w.fps, 2), status=w.status if w.source.connected else "OFFLINE", latency_ms=round(w.latency_ms, 1))
            for rt in self.rooms.values()
            for w in rt.workers.values()
        ]
        degraded = self.provider == "CPUExecutionProvider" or any(c.status != "OK" for c in cams)
        hb = EdgeHeartbeat(
            edge_node=self.settings.name,
            version=__version__,
            at=datetime.now(UTC),
            mode="DEGRADED" if degraded else "NORMAL",
            execution_provider=self.provider,
            queue_depth=self.store.pending(),
            cameras=cams,
            notes=None if self.uplink.online else f"offline: {self.uplink.last_error}"[:500],
        )
        with contextlib.suppress(CoreUnavailable, CoreRejected):
            self.client.heartbeat(hb)
        status = {"heartbeat": hb.model_dump(mode="json"), "uplink": self.uplink.stats, "online": self.uplink.online, "dead_letters": self.store.dead_count(), "evidence_pending": self.store.evidence_pending()}
        (self.settings.data_dir / "status.json").write_text(json.dumps(status, ensure_ascii=False, indent=2), "utf-8")

    def run(self, max_seconds: float | None = None) -> None:
        threads = [
            threading.Thread(target=self._uplink_loop, name="uplink", daemon=True),
            threading.Thread(target=self._identity_loop, name="identity", daemon=True),
            threading.Thread(target=self._evidence_loop, name="evidence", daemon=True),
        ]
        for t in threads:
            t.start()
        started = time.monotonic()
        next_cfg = next_state = next_hb = next_prune = 0.0
        try:
            while not self.stop.is_set():
                now = time.monotonic()
                if now >= next_cfg:
                    self.refresh_config()
                    next_cfg = now + self.settings.config_refresh_s
                if now >= next_state:
                    self.refresh_state()
                    next_state = now + self.settings.state_refresh_s
                if now >= next_hb:
                    self.heartbeat()
                    next_hb = now + self.settings.heartbeat_s
                if now >= next_prune:
                    self.store.prune(self.settings.keep_sent_days)
                    next_prune = now + 3600
                if max_seconds is not None and now - started >= max_seconds:
                    break
                self.stop.wait(0.5)
        finally:
            for rt in list(self.rooms.values()):
                rt.close()
            self.rooms.clear()
            # cố gửi nốt trước khi thoát (phần còn lại vẫn an toàn trong SQLite)
            self.uplink.run_once()
            self.stop.set()
            for t in threads:
                t.join(timeout=5)
