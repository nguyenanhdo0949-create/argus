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
import shutil
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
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
from argus_vision.scheduler import RateAllocator

from argus_edge import __version__
from argus_edge.camera import LiveSource
from argus_edge.client import CoreClient, CoreRejected, CoreUnavailable
from argus_edge.events import to_event
from argus_edge.recorder import Clip, RingBuffer, write_clip, write_still
from argus_edge.segments import SegmentRecorder
from argus_edge.settings import EdgeSettings
from argus_edge.store import NewEvidence, Store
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
    segments: SegmentRecorder | None = None


class RoomRuntime:
    """Một phòng thi đang giám sát (một ca thi), với mọi camera của phòng."""

    def __init__(self, agent: EdgeAgent, config: EdgeSessionConfig) -> None:
        self.agent, self.config = agent, config
        self.analyzer = RoomAnalyzer(config)
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.workers: dict[str, CameraWorker] = {}
        self._open_episodes: set[str] = (
            set()
        )  # sự kiện ACTIVE chưa ENDED ⇒ phòng được ưu tiên khung hình
        self.audio = self._audio_worker() if agent.settings.audio_enabled else None
        self.rf = self._rf_gateway() if agent.settings.rf_enabled else None
        for cam in config.cameras:
            self.workers[cam.camera_id] = CameraWorker(
                camera=cam,
                source=LiveSource(
                    agent.settings.source_overrides.get(cam.camera_id, cam.source),
                    cam.camera_id,
                    max_fps=1.5 * agent.settings.target_fps,
                ),
                pipeline=CameraPipeline(
                    cam, config, agent.models, roi_budget=agent.settings.roi_budget
                ),
                ring=RingBuffer(
                    agent.settings.clip_width,
                    agent.settings.clip_fps,
                    retain_s=agent.settings.clip_pre_s + agent.settings.clip_post_s + 15,
                ),
                segments=self._segments(cam.camera_id),
            )

    def _segments(self, camera_id: str) -> SegmentRecorder | None:
        st = self.agent.settings
        source = st.source_overrides.get(camera_id) or next(
            c.source for c in self.config.cameras if c.camera_id == camera_id
        )
        if not st.continuous_recording or not (
            source.startswith("rtsp://") or source.startswith("file:")
        ):
            return None
        return SegmentRecorder(
            camera_id,
            source[5:] if source.startswith("file:") else source,
            st.data_dir / "segments" / camera_id,
            segment_s=st.segment_seconds,
            retain_s=st.segment_retain_hours * 3600,
            quota_mb=st.segment_quota_gb * 1000,
            realtime_input=source.startswith("file:"),
        )

    def _audio_worker(self) -> Any:
        from argus_audio import HallAudioMonitor

        from argus_edge.audio import AudioWorker, MicSource, parse_array, parse_pose, parse_sector

        st = self.agent.settings
        array = parse_array(st.audio_array)
        if array.m != st.audio_channels:
            raise ValueError(
                f"Mảng {st.audio_array} có {array.m} mic nhưng audio_channels={st.audio_channels}"
            )
        seats = [(s.label, s.x_m, s.y_m) for s in self.config.seats]
        monitor = HallAudioMonitor(
            array, parse_pose(st.audio_pose), seats, sector=parse_sector(st.audio_sector)
        )
        device = (
            int(st.audio_device)
            if st.audio_device and st.audio_device.isdigit()
            else st.audio_device
        )
        return AudioWorker(
            self, MicSource(device, st.audio_channels), monitor, block_s=st.audio_block_s
        )

    def _rf_gateway(self) -> Any:
        from argus_edge.rf import RfGateway, SerialSource, UdpSource, build_tracker, parse_xy

        st = self.agent.settings
        sensors = {k: parse_xy(v) for k, v in st.rf_sensors.items()}
        sources: list[Any] = [SerialSource(p) for p in st.rf_ports]
        if st.rf_udp_port:
            sources.append(UdpSource(st.rf_udp_port, st.rf_udp_host))
        tracker = build_tracker(
            self.config, sensors, p0=st.rf_p0_dbm, n=st.rf_path_loss_n, ignore=st.rf_ignore_zones
        )
        return RfGateway(self, self.config, sources, tracker)

    def start(self) -> None:
        if self.rf is not None:
            self.rf.start()
        if self.audio is not None:
            self.audio.start()
        for w in self.workers.values():
            self.agent.rates.register(w.camera.camera_id, hi=self.agent.settings.target_fps)
            w.source.start()
            if w.segments is not None:
                w.segments.start()
            w.thread = threading.Thread(
                target=self._loop, args=(w,), name=f"proc-{w.camera.camera_id[:8]}", daemon=True
            )
            w.thread.start()
        log.info(
            "Bắt đầu giám sát phòng %s (ca %s) với %d camera",
            self.config.room_code,
            self.config.session_id,
            len(self.workers),
        )

    def close(self) -> None:
        self.stop.set()
        if self.audio is not None:
            self.audio.close()
        if self.rf is not None:
            self.rf.close()
        for w in self.workers.values():
            w.source.stop()
            if w.segments is not None:
                w.segments.stop()
            if w.thread:
                w.thread.join(timeout=5)
            self.agent.rates.unregister(w.camera.camera_id)
        with self.lock:
            ems = self.analyzer.close(time.time())
            rows = self.analyzer.drain_minutes(flush=True)
        self.agent.emit(self, ems)
        self.agent.queue_signals(rows)
        log.info("Kết thúc giám sát phòng %s", self.config.room_code)

    def _loop(self, w: CameraWorker) -> None:
        rates, key = self.agent.rates, w.camera.camera_id
        last_seq, last_proc, n, t_fps = 0, 0.0, 0, time.monotonic()
        while not self.stop.is_set():
            # Nhịp do bộ phân bổ "đổ nước" cấp (P6.3): đủ tài nguyên ⇒ target_fps; quá tải ⇒ mọi camera giảm đều
            period = 1.0 / max(1e-3, rates.rate(key))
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
                rates.observe(
                    key, obs.timings_ms.get("infer", 0.0) / 1000.0
                )  # thời gian phục vụ, không tính chờ
                w.ring.push(frame, ts)
                self.on_observation(w, obs)
            except Exception:  # một khung lỗi không được dừng camera
                log.exception("Lỗi xử lý khung camera %s", w.camera.camera_id)
                continue
            w.latency_ms = obs.timings_ms.get("total", 0.0)
            w.status = (
                "TAMPERED"
                if obs.health.status == "TAMPERED"
                else (
                    "DEGRADED"
                    if obs.health.status == "DEGRADED" or not w.source.connected
                    else "OK"
                )
            )
            n += 1
            el = time.monotonic() - t_fps
            if el >= 5:
                w.fps, n, t_fps = n / el, 0, time.monotonic()

    def _track_episodes(self, ems: list[RoomEmission]) -> None:
        before = bool(self._open_episodes)
        for em in ems:
            if em.state is EventState.ACTIVE:
                self._open_episodes.add(em.episode)
            elif em.state is EventState.ENDED:
                self._open_episodes.discard(em.episode)
        if bool(self._open_episodes) != before:
            weight = self.agent.settings.suspect_weight if self._open_episodes else 1.0
            for cid in self.workers:
                self.agent.rates.set_weight(cid, weight)

    def on_observation(self, w: CameraWorker, obs: CameraObservation) -> None:
        for o in obs.overlay:
            if o.get("seat"):
                w.boxes[o["seat"]] = tuple(o["box"])
        with self.lock:
            ems = self.analyzer.observe(obs)
            rows = self.analyzer.drain_minutes()
        self._track_episodes(ems)
        self.agent.emit(self, ems, camera_hint=obs.camera_id)
        self.agent.queue_signals(rows)
        for key, probe in obs.probes:
            self.agent.identity_q_put(self, key, probe, obs.ts)


class EdgeAgent:
    def __init__(
        self, settings: EdgeSettings, client: CoreClient, store: Store, models: Models
    ) -> None:
        self.settings, self.client, self.store, self.models = settings, client, store, models
        self.uplink = Uplink(client, store, settings.name, settings.batch_max)
        self.rooms: dict[str, RoomRuntime] = {}  # room_id → runtime
        self.stop = threading.Event()
        self._identity_q: queue.Queue[tuple[RoomRuntime, str, FaceProbe, float]] = queue.Queue(
            maxsize=32
        )
        self._clips: list[ClipJob] = []
        self._clips_lock = threading.Lock()
        self.provider = active_provider(models.pose.session)
        self.rates = RateAllocator(budget=settings.infer_budget, floor_fps=settings.min_fps)
        self.evidence_skipped = 0
        self._overloaded = False

    # ── phát sự kiện ─────────────────────────────────────────────
    def emit(
        self, rt: RoomRuntime, ems: list[RoomEmission], camera_hint: str | None = None
    ) -> None:
        for em in ems:
            ev = to_event(
                em,
                edge_node=self.settings.name,
                seq=self.store.next_seq(),
                session_id=rt.config.session_id,
                room_id=rt.config.room_id,
                model_versions=self.models.versions,
            )
            self.store.put("event", ev.model_dump(mode="json", by_alias=True), ref=str(ev.event_id))
            log.info(
                "Sự kiện %s %s ghế=%s p=%.2f",
                em.behavior.value,
                em.state.value,
                em.seat_label or "-",
                em.p_candidate or 0.0,
            )
            if em.state is EventState.ACTIVE and self.settings.evidence:
                self._schedule_clip(rt, em, camera_hint)

    def _schedule_clip(self, rt: RoomRuntime, em: RoomEmission, camera_hint: str | None) -> None:
        cam_id = em.camera_id or camera_hint or next(iter(rt.workers), None)
        if cam_id is None or cam_id not in rt.workers:
            return
        w = rt.workers[cam_id]
        followup = to_event(
            em,
            edge_node=self.settings.name,
            seq=0,
            session_id=rt.config.session_id,
            room_id=rt.config.room_id,
            model_versions=self.models.versions,
            state=EventState.UPDATED,
        ).model_dump(mode="json", by_alias=True)
        caption = f"{rt.config.room_code} | {em.seat_label or 'ROOM'} | {em.behavior.value[:3]} | cam {cam_id[:8]}"
        # Cắt từ đoạn gốc ⇒ đợi thêm một đoạn để đoạn chứa mốc cuối kịp đóng (ffmpeg chỉ liệt kê đoạn đã ghi xong)
        wait_segment = (
            self.settings.segment_seconds + 1.5
            if w.segments is not None and self.settings.evidence_from_segments
            else 0.0
        )
        job = ClipJob(
            uuid.uuid4().hex,
            cam_id,
            em.ts_start,
            em.ts_start + self.settings.clip_post_s + wait_segment,
            caption,
            w.boxes.get(em.seat_label or ""),
            followup,
            str(rt.config.session_id),
        )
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
                res = self.client.verify_face(
                    str(rt.config.session_id),
                    str(seat.seat_assignment_id),
                    [float(x) for x in probe.embedding],
                    probe.quality,
                )
            except (CoreUnavailable, CoreRejected) as exc:
                log.warning("Không xác thực được ghế %s: %s", seat.label, exc)
                continue
            with rt.lock:
                ems = rt.analyzer.identity_result(key, ts, res.get("match"), res.get("score"))
            self.emit(rt, ems)

    def _evidence_loop(self) -> None:
        out_dir = self.settings.data_dir / "evidence"
        last_prune = 0.0
        while not self.stop.is_set():
            now = time.time()
            if now - last_prune >= 60:  # vòng lưu đoạn ghi liên tục (tuổi + hạn mức đĩa)
                last_prune = now
                for r in list(self.rooms.values()):
                    for w in r.workers.values():
                        if w.segments is not None:
                            try:
                                w.segments.prune(now)
                            except OSError:
                                log.warning("Không dọn được đoạn ghi của %s", w.camera.camera_id)
            with self._clips_lock:
                ready = [j for j in self._clips if j.due <= now]
                self._clips = [j for j in self._clips if j.due > now]
            for job in ready:
                rt = next(
                    (r for r in list(self.rooms.values()) if job.camera_id in r.workers), None
                )
                if rt is None:
                    continue
                if self.low_disk_mb() is not None:
                    # Đĩa sắp đầy: ngừng ghi clip (sự kiện vẫn gửi — rất nhỏ) thay vì để SQLite/hàng đợi hỏng
                    self.evidence_skipped += 1
                    if self.evidence_skipped == 1 or self.evidence_skipped % 50 == 0:
                        log.warning(
                            "Đĩa còn %s MB < %s MB — bỏ ghi bằng chứng (%d lần)",
                            self.low_disk_mb(),
                            self.settings.evidence_min_free_mb,
                            self.evidence_skipped,
                        )
                    continue
                w = rt.workers[job.camera_id]
                t0 = job.ts_start - self.settings.clip_pre_s
                t1 = job.ts_start + self.settings.clip_post_s
                frames = w.ring.window(t0, t1)
                try:
                    # Ưu tiên đoạn gốc (không mã hóa lại); thiếu đoạn ⇒ clip có chú thích từ bộ đệm vòng
                    clip = (
                        w.segments.extract(t0, t1, out_dir)
                        if w.segments is not None and self.settings.evidence_from_segments
                        else None
                    ) or write_clip(
                        frames, out_dir, job.caption, job.box, w.ring.scale, self.settings.clip_fps
                    )
                    onset = min(frames, key=lambda f: abs(f[0] - job.ts_start)) if frames else None
                    still = (
                        write_still(onset, out_dir, job.caption, job.box, w.ring.scale)
                        if onset
                        else None
                    )
                except Exception:
                    log.exception("Không ghi được clip bằng chứng")
                    continue
                # Cùng khoảnh khắc từ các camera khác trong phòng ⇒ Console phát đồng bộ các góc quay (P3.4)
                angles = self._angle_clips(rt, job.camera_id, t0, t1, out_dir)
                items = [
                    (item, kind, cam)
                    for item, kind, cam in (
                        (still, "frame", job.camera_id),
                        (clip, "clip", job.camera_id),
                        *((c, "clip", cid) for cid, c in angles),
                    )
                    if item is not None
                ]
                self.store.add_evidence_group(
                    [
                        NewEvidence(
                            grp=job.grp,
                            path=item.path,
                            kind=kind,
                            content_type=item.mime,
                            sha256=item.sha256,
                            size=item.size,
                            session_id=job.session_id,
                            camera_id=cam,
                            captured_from=datetime.fromtimestamp(item.ts_from, UTC).isoformat(),
                            captured_to=datetime.fromtimestamp(item.ts_to, UTC).isoformat(),
                            followup=job.followup,
                            subject_box=list(item.subject_box) if item.subject_box else None,
                        )
                        for item, kind, cam in items
                    ]
                )
            self.stop.wait(0.5)

    def _angle_clips(
        self, rt: RoomRuntime, camera_id: str, t0: float, t1: float, out_dir: Path
    ) -> list[tuple[str, Clip]]:
        """Clip cùng khoảng [t0, t1] từ các camera KHÁC của phòng, cắt từ đoạn ghi liên tục (không mã hóa lại).
        Chỉ khi đã bật ghi liên tục — không có đoạn thì không có góc quay phụ (bộ đệm vòng chỉ giữ camera gây sự kiện)."""
        if not (self.settings.evidence_all_angles and self.settings.evidence_from_segments):
            return []
        out: list[tuple[str, Clip]] = []
        for cid, other in list(rt.workers.items()):
            if cid == camera_id or other.segments is None:
                continue
            try:
                clip = other.segments.extract(t0, t1, out_dir)
            except OSError:
                log.warning("Không cắt được góc quay %s", cid)
                continue
            if clip is not None:
                out.append((cid, clip))
        return out

    # ── vòng chính ───────────────────────────────────────────────
    def _pick_sessions(self, configs: list[EdgeSessionConfig]) -> dict[str, EdgeSessionConfig]:
        now = datetime.now(UTC)
        chosen: dict[str, EdgeSessionConfig] = {}
        for c in configs:
            if not (
                c.starts_at - timedelta(minutes=30) <= now <= c.ends_at + timedelta(minutes=15)
            ):
                continue
            cur = chosen.get(str(c.room_id))
            if cur is None or abs((c.starts_at - now).total_seconds()) < abs(
                (cur.starts_at - now).total_seconds()
            ):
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
                rt.analyzer.set_state(
                    st["status"],
                    {uuid.UUID(x) for x in st["permitted_absences"]},
                    {uuid.UUID(x) for x in st["reverify_seat_assignments"]},
                )

    def low_disk_mb(self) -> int | None:
        """Dung lượng trống (MB) nếu dưới ngưỡng ARGUS_EDGE_EVIDENCE_MIN_FREE_MB, ngược lại None."""
        try:
            free = shutil.disk_usage(self.settings.data_dir).free // 2**20
        except OSError:
            return None
        return int(free) if free < self.settings.evidence_min_free_mb else None

    def heartbeat(self) -> None:
        cams = [
            CameraHealth(
                camera_id=w.camera.camera_id,
                fps=round(w.fps, 2),
                status=w.status if w.source.connected else "OFFLINE",
                latency_ms=round(w.latency_ms, 1),
            )
            for rt in self.rooms.values()
            for w in rt.workers.values()
        ]
        # Nhà cung cấp suy luận có thể đổi khi đang chạy (GPU lỗi ⇒ tự chuyển CPU)
        self.provider = active_provider(self.models.pose.session)
        fell_back = any(
            getattr(m, "fell_back", False)
            for m in (self.models.pose, self.models.roi_detector, self.models.frame_detector)
            if m is not None
        )
        low = self.low_disk_mb()
        notes = [f"offline: {self.uplink.last_error}"] if not self.uplink.online else []
        notes += ["GPU lỗi — đang suy luận bằng CPU"] if fell_back else []
        notes += [f"đĩa còn {low} MB — tạm ngừng ghi bằng chứng"] if low is not None else []
        degraded = (
            self.provider == "CPUExecutionProvider"
            or fell_back
            or low is not None
            or any(c.status != "OK" for c in cams)
        )
        hb = EdgeHeartbeat(
            edge_node=self.settings.name,
            version=__version__,
            at=datetime.now(UTC),
            mode="DEGRADED" if degraded else "NORMAL",
            execution_provider=self.provider,
            queue_depth=self.store.pending(),
            cameras=cams,
            notes="; ".join(notes)[:500] or None,
        )
        with contextlib.suppress(CoreUnavailable, CoreRejected):
            self.client.heartbeat(hb)
        sched = self.rates.snapshot()
        if sched["overloaded"] != self._overloaded:
            self._overloaded = sched["overloaded"]
            (log.warning if self._overloaded else log.info)(
                "Bộ suy luận %s: %s",
                "QUÁ TẢI — mọi camera giảm tốc độ đều" if self._overloaded else "hết quá tải",
                json.dumps(sched["cameras"], ensure_ascii=False),
            )
        status = {
            "heartbeat": hb.model_dump(mode="json"),
            "uplink": self.uplink.stats,
            "online": self.uplink.online,
            "dead_letters": self.store.dead_count(),
            "evidence_pending": self.store.evidence_pending(),
            "scheduler": sched,
        }
        (self.settings.data_dir / "status.json").write_text(
            json.dumps(status, ensure_ascii=False, indent=2), "utf-8"
        )

    def renew_cert_if_due(self) -> bool:
        """Chứng chỉ mTLS còn < cert_renew_before_days ngày ⇒ khóa mới + CSR ⇒ /edge/cert ⇒ thay tệp."""
        from argus_edge import pki

        d = self.settings.data_dir
        if not pki.needs_renewal(d, self.settings.cert_renew_before_days):
            return False
        try:
            key_pem, csr = pki.new_key_and_csr()
            res = self.client.renew_cert(csr)
        except (CoreUnavailable, CoreRejected) as exc:
            log.warning("Chưa gia hạn được chứng chỉ mTLS: %s", exc)
            return False
        pki.save(d, key_pem, res["client_cert_pem"], res["ca_cert_pem"])
        self.client.use_cert(pki.client_cert(d))
        log.info("Đã gia hạn chứng chỉ mTLS, hạn mới %s", res["cert_not_after"])
        return True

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
                    self.renew_cert_if_due()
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
