"""Pipeline một camera (`CameraPipeline`) và bộ phân tích cấp phòng (`RoomAnalyzer`).

    khung hình ─► sức khỏe camera ─► pose ─► ByteTrack ─► gán ghế ─► hướng đầu + đường cơ sở
               └► ROI vùng bàn/tay (lập lịch ngân sách) ─► detector vật thể
               └► FaceMesh (ngân sách) ─► miệng/ánh mắt      └► thăm dò danh tính (theo lịch)
    ─► tín hiệu từng ghế ─► RoomAnalyzer: gộp đa camera ─► máy trạng thái ─► hợp nhất log-odds
    ─► phát xạ sự kiện (ACTIVE/UPDATED/ENDED) + tổng hợp theo phút

Không bao giờ "đoán" khi mù: camera bị che/tối/đóng băng ⇒ mọi ghế của camera đó là KHÔNG QUAN SÁT
(chỉ phát V16), ghế bị người khác che khuất ⇒ không kết luận vắng mặt.
"""

from __future__ import annotations

import statistics
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import numpy as np
import numpy.typing as npt
from argus_contracts import (
    BEHAVIOR_META,
    Behavior,
    CameraConfig,
    EdgeSessionConfig,
    EventState,
    SessionPhase,
    SignalMinute,
)

from argus_vision.cues import SeatView, det_strength, head_point, object_hits, seat_cues, wrists
from argus_vision.facemesh import FaceMesh, MouthActivity
from argus_vision.fusion import CandidateEvidence, event_llr, logit, sigmoid
from argus_vision.headpose import HeadBaseline, head_pose_from_keypoints
from argus_vision.health import CameraHealthMonitor, HealthReading
from argus_vision.identity import FaceEncoder, FaceProbe, IdentityTracker, head_box
from argus_vision.roi import RoiScheduler, roi_for
from argus_vision.runtime import INFER_CLOCK
from argus_vision.seats import Binding, SeatBinder, SeatGeom, SeatLayout, shoulder_width
from argus_vision.signals import BehaviorMachine, Cue, Emission
from argus_vision.tracking import ByteTracker, Track
from argus_vision.types import Box
from argus_vision.yolo import YoloDetector, YoloPose

Frame = npt.NDArray[np.uint8]
BLIND_KINDS = {"occluded", "dark", "frozen", "displaced"}
#: Giai đoạn phát/thu bài: đứng dậy, chuyền giấy, giám thị đi lại là BÌNH THƯỜNG
PHASE_SUPPRESS: dict[SessionPhase, frozenset[Behavior]] = {
    SessionPhase.DISTRIBUTION: frozenset(
        {
            Behavior.V02_ABSENCE,
            Behavior.V03_EXTRA_PERSON,
            Behavior.V10_PASSING_OBJECT,
            Behavior.V08_LOOKING_AT_NEIGHBOR,
            Behavior.V09_TALKING,
        }
    ),
    SessionPhase.COLLECTION: frozenset(
        {
            Behavior.V02_ABSENCE,
            Behavior.V03_EXTRA_PERSON,
            Behavior.V10_PASSING_OBJECT,
            Behavior.V08_LOOKING_AT_NEIGHBOR,
            Behavior.V09_TALKING,
        }
    ),
}


@dataclass
class Models:
    pose: YoloPose
    roi_detector: YoloDetector | None = None
    frame_detector: YoloDetector | None = None
    facemesh: FaceMesh | None = None
    face_encoder: FaceEncoder | None = None
    versions: dict[str, str] = field(default_factory=dict)


@dataclass
class SeatObservation:
    key: str
    present: bool | None
    track_id: int | None
    cues: dict[Behavior, Cue | None]
    attention_off: bool | None = None


@dataclass
class CameraObservation:
    camera_id: str
    ts: float
    health: HealthReading
    seats: dict[str, SeatObservation]
    probes: list[tuple[str, FaceProbe]] = field(default_factory=list)
    persons: int = 0
    blind: bool = False
    roi_coverage_ok: bool = True
    timings_ms: dict[str, float] = field(default_factory=dict)
    overlay: list[dict[str, Any]] = field(default_factory=list)


class CameraPipeline:
    def __init__(
        self,
        camera: CameraConfig,
        session: EdgeSessionConfig,
        models: Models,
        *,
        roi_budget: int = 6,
        facemesh_budget: int = 2,
        probe_budget: int = 2,
    ) -> None:
        self.camera, self.session, self.models = camera, session, models
        self.policy = session.policy
        self.desk = camera.role == "desk"
        self.tracker = ByteTracker()
        self.health = CameraHealthMonitor()
        self.roi = RoiScheduler(budget=roi_budget)
        self.facemesh_budget, self.probe_budget = facemesh_budget, probe_budget
        self.layout: SeatLayout | None = None
        self.binder: SeatBinder | None = None
        self.baselines: dict[tuple[str, int], HeadBaseline] = {}
        self.scan: dict[str, tuple[float, list[Any]]] = {}
        self.mouth: dict[str, MouthActivity] = {}
        self.mesh: dict[str, tuple[float, float, float]] = {}  # ghế → (ts, miệng, ánh mắt)
        self._mesh_last: dict[str, float] = {}

    # ── thiết lập ────────────────────────────────────────────────
    def _ensure_layout(self, w: int, h: int) -> None:
        if self.layout is not None:
            return
        seats = self.session.seats
        if self.camera.seat_ids:
            wanted = set(self.camera.seat_ids)
            seats = [s for s in seats if s.seat_id in wanted]
        if self.desk:
            s = seats[0] if seats else None
            key = str(s.seat_id) if s else "DESK"
            geom = SeatGeom(
                key=key,
                label=s.label if s else "DESK",
                seat_id=s.seat_id if s else None,
                candidate_id=s.candidate_id if s else None,
                seat_assignment_id=s.seat_assignment_id if s else None,
                accommodation=dict(s.accommodation) if s else {},
            )
            self.layout = SeatLayout({key: geom}, None, 1.2, (w, h))
        else:
            self.layout = SeatLayout.from_config(
                seats, self.camera, (w, h), self.session.neighbor_distance_m
            )
        self.binder = SeatBinder(self.layout)

    def _desk_binding(self, tracks: list[Track], w: int, h: int) -> Binding:
        assert self.layout is not None
        key = next(iter(self.layout.seats))
        if not tracks:
            return Binding({}, {}, {}, [])

        def centrality(t: Track) -> float:
            b = t.box
            off = abs(b.cx - w / 2) / w + abs(b.cy - h / 2) / h
            return b.area / (w * h) - 0.5 * off

        main = max(tracks, key=centrality)
        others = [t.id for t in tracks if t.id != main.id and t.box.area >= 0.15 * main.box.area]
        return Binding({key: main.id}, {main.id: key}, {key: others} if others else {}, [])

    # ── xử lý một khung hình ─────────────────────────────────────
    def process(
        self, frame: Frame, ts: float, probe_keys: set[str] | None = None
    ) -> CameraObservation:
        h, w = frame.shape[:2]
        self._ensure_layout(w, h)
        assert self.layout is not None
        assert self.binder is not None
        timings: dict[str, float] = {}
        t0 = time.perf_counter()
        busy0 = INFER_CLOCK.thread_busy()
        health = self.health.update(frame, ts)
        timings["health"] = (time.perf_counter() - t0) * 1000
        if health.status == "TAMPERED" and health.kind in BLIND_KINDS:
            return CameraObservation(
                self.camera.camera_id, ts, health, {}, blind=True, timings_ms=timings
            )

        t1 = time.perf_counter()
        persons = self.models.pose(frame)
        timings["pose"] = (time.perf_counter() - t1) * 1000
        tracks = self.tracker.update(persons, ts)
        binding = self._desk_binding(tracks, w, h) if self.desk else self.binder.update(tracks, ts)
        by_id = {t.id: t for t in tracks}
        seated_h = [by_id[tid].box.h for tid in binding.track_to_seat if tid in by_id]
        med_h = statistics.median(seated_h) if seated_h else None

        views: dict[str, SeatView] = {}
        occluded: set[str] = set()
        live_baselines: set[tuple[str, int]] = set()
        for key, geom in self.layout.seats.items():
            tid = binding.seat_to_track.get(key)
            t = by_id.get(tid) if tid is not None else None
            person = t.smoothed if t is not None else None
            v = SeatView(key=key, label=geom.label, person=person, neighbors=list(geom.neighbors))
            if person is not None and tid is not None:
                v.shoulder_w = shoulder_width(person)
                v.head_xy = head_point(person)
                pose = head_pose_from_keypoints(person)
                v.pose = pose
                bl = self.baselines.setdefault(
                    (key, tid), HeadBaseline(self.policy.baseline_window_s)
                )
                live_baselines.add((key, tid))
                if pose is not None:
                    bl.update(ts, pose)
                    v.delta = bl.delta(pose)
            elif (
                tid is None
                and geom.img_xy is not None
                and any(tr.box.contains(*geom.img_xy) for tr in tracks)
            ):
                # Ghế trống trên ảnh nhưng điểm ghế nằm trong hộp của người khác ⇒ bị che, không kết luận
                occluded.add(key)
            v.intruders = [
                (
                    by_id[i].smoothed,
                    bool(not self.desk and med_h and by_id[i].box.h >= 1.35 * med_h),
                )
                for i in binding.intruders.get(key, [])
                if i in by_id
            ]
            views[key] = v
        for k in [k for k in self.baselines if k not in live_baselines and k[1] not in by_id]:
            self.baselines.pop(k)

        t2 = time.perf_counter()
        self._scan_objects(frame, ts, views, w, h)
        timings["objects"] = (time.perf_counter() - t2) * 1000
        t3 = time.perf_counter()
        self._facemesh(frame, ts, views, w, h)
        timings["facemesh"] = (time.perf_counter() - t3) * 1000
        probes = self._probes(frame, probe_keys or set(), views, w, h)

        seats: dict[str, SeatObservation] = {}
        overlay = []
        for key, v in views.items():
            tid = binding.seat_to_track.get(key)
            present: bool | None = v.person is not None
            if not present and key in occluded:
                present = None
            cues = seat_cues(v, views, self.policy) if v.person is not None else {}
            att = None if v.delta is None else bool(abs(v.delta[0]) > 30.0)
            seats[key] = SeatObservation(
                key, present, tid if v.person is not None else None, cues, att
            )
            if v.person is not None:
                flags = [b.value[:3] for b, c in cues.items() if c is not None and c.score >= 0.5]
                overlay.append(
                    {
                        "seat": v.label,
                        "track": tid,
                        "box": [round(x) for x in v.person.box.as_tuple()],
                        "yaw": round(v.delta[0], 1) if v.delta else None,
                        "flags": flags,
                    }
                )
        for i in binding.unbound:
            if i in by_id:
                overlay.append(
                    {
                        "seat": None,
                        "track": i,
                        "box": [round(x) for x in by_id[i].box.as_tuple()],
                        "flags": [],
                    }
                )
        timings["total"] = (time.perf_counter() - t0) * 1000
        timings["infer"] = (
            INFER_CLOCK.thread_busy() - busy0
        ) * 1000  # thời gian giữ bộ suy luận (không tính chờ)
        return CameraObservation(
            self.camera.camera_id,
            ts,
            health,
            seats,
            probes,
            len(persons),
            False,
            self.roi.coverage_ok,
            timings,
            overlay,
        )

    def _scan_objects(
        self, frame: Frame, ts: float, views: dict[str, SeatView], w: int, h: int
    ) -> None:
        assert self.layout is not None
        if self.desk and self.models.frame_detector is not None:
            key = next(iter(views))
            dets = self.models.frame_detector(frame)
            self.scan[key] = (
                ts,
                object_hits([(d.label, d.score, d.box) for d in dets], views[key].person),
            )
        elif self.models.roi_detector is not None:
            susp: dict[str, float] = {}
            for key, v in views.items():
                if v.person is None:
                    continue
                s = 0.0
                if v.delta is not None and v.delta[1] < -20.0:
                    s = 0.6
                if not wrists(v.person):
                    s = max(s, 0.5)
                prev = self.scan.get(key)
                if prev and prev[1]:
                    s = max(s, max(det_strength(x.score) for x in prev[1]))
                susp[key] = s
            for key in self.roi.select(ts, susp):
                box = roi_for(views[key].person, self.layout.seats[key].zone, w, h)
                if box is None:
                    continue
                crop = frame[int(box.y1) : int(box.y2), int(box.x1) : int(box.x2)]
                if crop.size == 0:
                    continue
                dets = self.models.roi_detector(crop)
                mapped = [
                    (
                        d.label,
                        d.score,
                        Box(
                            d.box.x1 + box.x1,
                            d.box.y1 + box.y1,
                            d.box.x2 + box.x1,
                            d.box.y2 + box.y1,
                        ),
                    )
                    for d in dets
                ]
                self.scan[key] = (ts, object_hits(mapped, views[key].person))
        for key, v in views.items():
            sc = self.scan.get(key)
            if (
                sc is not None
                and v.person is not None
                and ts - sc[0] <= self.roi.max_staleness_s + 1.0
            ):
                v.objects = sc[1]

    def _facemesh(
        self, frame: Frame, ts: float, views: dict[str, SeatView], w: int, h: int
    ) -> None:
        if self.models.facemesh is None:
            return
        cands = []
        for key, v in views.items():
            if v.person is None:
                continue
            hb = head_box(v.person, w, h)
            if hb is None or min(hb.w, hb.h) < 64:
                continue
            cands.append((self._mesh_last.get(key, 0.0), key, hb))
        cands.sort()
        for _, key, hb in cands[: self.facemesh_budget]:
            self._mesh_last[key] = ts
            res = self.models.facemesh.analyze(
                frame[int(hb.y1) : int(hb.y2), int(hb.x1) : int(hb.x2)]
            )
            if res is None:
                continue
            mouth = self.mouth.setdefault(key, MouthActivity()).update(ts, res.jaw_open)
            self.mesh[key] = (ts, mouth, res.gaze_x)
        for key, v in views.items():
            m = self.mesh.get(key)
            if m is not None and ts - m[0] <= 1.0 and v.person is not None:
                v.mouth, v.gaze_x = m[1], m[2]

    def _probes(
        self, frame: Frame, keys: set[str], views: dict[str, SeatView], w: int, h: int
    ) -> list[tuple[str, FaceProbe]]:
        if self.models.face_encoder is None or not keys:
            return []
        out = []
        for key in keys:
            v = views.get(key)
            if (
                v is None
                or v.person is None
                or v.pose is None
                or not v.pose.frontal
                or abs(v.pose.yaw) > 25
            ):
                continue
            hb = head_box(v.person, w, h)
            if hb is None:
                continue
            probe = self.models.face_encoder.encode(
                frame[int(hb.y1) : int(hb.y2), int(hb.x1) : int(hb.x2)]
            )
            if probe is not None:
                out.append((key, probe))
            if len(out) >= self.probe_budget:
                break
        return out


# ══════════════════════════════════════════════════════════════════
@dataclass
class RoomEmission:
    behavior: Behavior
    state: EventState
    ts_start: float
    ts_end: float | None
    confidence: float
    log_lr: float
    p_candidate: float | None
    features: dict[str, Any]
    episode: str
    seat_key: str | None = None
    seat_id: UUID | None = None
    seat_label: str | None = None
    candidate_id: UUID | None = None
    track_id: int | None = None
    camera_id: str | None = None


@dataclass
class _Minute:
    start: float
    observed: float = 0.0
    present: float = 0.0
    posed: float = 0.0
    off: float = 0.0
    max_p: float = 0.0
    events: int = 0


def to_dt(ts: float) -> datetime:
    return datetime.fromtimestamp(ts, UTC)


class RoomAnalyzer:
    """Gộp quan sát của mọi camera trong phòng → máy trạng thái theo (ghế, hành vi) → sự kiện."""

    FRESH_S = 1.0
    ARM_V02_S = 10.0

    def __init__(self, config: EdgeSessionConfig, update_every_s: float = 15.0) -> None:
        self.config = config
        self.policy = config.policy
        self.update_every_s = update_every_s
        self.enabled = {
            b
            for b in Behavior
            if self.policy.params(b).enabled and self.policy.mode in BEHAVIOR_META[b].modes
        }
        self.seats = {str(s.seat_id): s for s in config.seats}
        self.machines: dict[tuple[str, Behavior], BehaviorMachine] = {}
        self._seat_behaviors: dict[str, set[Behavior]] = {}
        self._latest: dict[str, dict[Behavior, dict[str, tuple[float, Cue | None]]]] = {}
        self._present: dict[str, dict[str, tuple[float, bool | None, int | None]]] = {}
        self._occupied_s: dict[str, float] = {}
        self._seat_last: dict[str, float] = {}
        self.evidence: dict[UUID, CandidateEvidence] = {}
        self.identity: dict[str, IdentityTracker] = {}
        self.permitted: set[UUID] = set()
        self.status = "IN_PROGRESS"
        self._minutes: dict[UUID, _Minute] = {}
        self._minute_rows: list[SignalMinute] = []
        self._track_of: dict[str, int | None] = {}

    # ── trạng thái ca thi từ Core ─────────────────────────────────
    @property
    def monitoring(self) -> bool:
        return self.status == "IN_PROGRESS"

    def phase(self, ts: float) -> SessionPhase:
        now = to_dt(ts)
        if now < self.config.starts_at + timedelta(minutes=2):
            return SessionPhase.DISTRIBUTION
        if now > self.config.ends_at:
            return SessionPhase.COLLECTION
        if now > self.config.ends_at - timedelta(minutes=self.policy.final_minutes):
            return SessionPhase.FINAL_MINUTES
        return SessionPhase.WORKING

    def set_state(self, status: str, permitted: set[UUID], reverify: set[UUID]) -> None:
        self.status = status
        self.permitted = set(permitted)
        for key, s in self.seats.items():
            if s.seat_assignment_id in reverify:
                self._idt(key).force()

    def _idt(self, key: str) -> IdentityTracker:
        it = self.identity.get(key)
        if it is None:
            it = self.identity[key] = IdentityTracker(interval_s=self.policy.reverify_interval_s)
        return it

    def probe_keys(self, ts: float) -> set[str]:
        """Ghế cần thăm dò danh tính lúc này (có thí sinh, đang ngồi, đến hạn)."""
        if not self.monitoring or Behavior.V01_IDENTITY_MISMATCH not in self.enabled:
            return set()
        out = set()
        for key, s in self.seats.items():
            if s.candidate_id is None or s.seat_assignment_id is None:
                continue
            seen = self._present.get(key, {})
            if any(v[1] for v in seen.values()) and self._idt(key).due(ts):
                out.add(key)
        return out

    # ── máy trạng thái ───────────────────────────────────────────
    def _machine(self, key: str, b: Behavior) -> BehaviorMachine:
        m = self.machines.get((key, b))
        if m is None:
            params = self.policy.params(b)
            if b is Behavior.V01_IDENTITY_MISMATCH:
                # Quan sát rời rạc (mỗi lần thăm dò); xác nhận thời gian đã nằm ở chuỗi không khớp
                params = params.model_copy(update={"t_on": 0.0})
            m = self.machines[(key, b)] = BehaviorMachine(b, params, self.update_every_s)
            self._seat_behaviors.setdefault(key, set()).add(b)
        return m

    def _feed(
        self, ts: float, key: str, b: Behavior, cue: Cue | None, camera_id: str | None = None
    ) -> list[RoomEmission]:
        if b not in self.enabled:
            return []
        suppressed = not self.monitoring or b in PHASE_SUPPRESS.get(self.phase(ts), frozenset())
        m = self._machine(key, b)
        if suppressed and not m.active:
            cue = None
        em = m.update(ts, cue)
        return [self._wrap(em, key, camera_id)] if em else []

    def _wrap(self, em: Emission, key: str, camera_id: str | None) -> RoomEmission:
        seat = self.seats.get(key)
        params = self.policy.params(em.behavior)
        acc = float(seat.accommodation.get(em.behavior.value, 1.0)) if seat else 1.0
        llr = event_llr(params, em.confidence, acc)
        p: float | None = None
        cand = seat.candidate_id if seat else None
        if cand is not None:
            ev = self.evidence.setdefault(cand, CandidateEvidence(self.policy.base_rate))
            ev.add(
                em.ts_start if em.state is EventState.ACTIVE else em.ts_end or em.ts_start,
                em.state,
                params,
                em.confidence,
                em.episode,
                acc,
            )
            p = ev.p(max(em.ts_start, em.ts_end or em.ts_start))
            mn = self._minutes.get(cand)
            if mn is not None:
                mn.max_p = max(mn.max_p, p)
                mn.events += em.state is EventState.ACTIVE
        else:
            p = sigmoid(logit(self.policy.base_rate) + llr)
        feats = dict(em.features)
        if camera_id:
            feats.setdefault("camera_id", camera_id)
        feats["phase"] = self.phase(em.ts_start).value
        feats["episode"] = em.episode
        if seat is None and not key.startswith("cam:"):
            feats["virtual_seat"] = key  # camera chưa hiệu chuẩn: ghế ảo theo track
        return RoomEmission(
            behavior=em.behavior,
            state=em.state,
            ts_start=em.ts_start,
            ts_end=em.ts_end,
            confidence=em.confidence,
            log_lr=round(max(-20.0, min(20.0, llr)), 3),
            p_candidate=round(p, 4) if p is not None else None,
            features=feats,
            episode=em.episode,
            seat_key=key if seat else None,
            seat_id=seat.seat_id if seat else None,
            seat_label=seat.label if seat else None,
            candidate_id=cand,
            track_id=self._track_of.get(key),
            camera_id=camera_id,
        )

    # ── quan sát từ camera ───────────────────────────────────────
    def observe(self, obs: CameraObservation) -> list[RoomEmission]:
        ts = obs.ts
        out: list[RoomEmission] = []
        cam_key = f"cam:{obs.camera_id}"
        metrics = {
            k: v
            for k, v in obs.health.metrics.items()
            if k in ("brightness", "sharpness", "shift", "flat_ratio")
        }
        tamper = Cue(
            obs.health.tamper,
            {"camera_id": obs.camera_id, "kind": obs.health.kind or "none", **metrics},
        )
        out += self._feed(ts, cam_key, Behavior.V16_CAMERA_TAMPER, tamper, obs.camera_id)

        for key, so in obs.seats.items():
            self._present.setdefault(key, {})[obs.camera_id] = (ts, so.present, so.track_id)
            if so.track_id is not None:
                self._track_of[key] = so.track_id
            per_b = self._latest.setdefault(key, {})
            for b, cue in so.cues.items():
                per_b.setdefault(b, {})[obs.camera_id] = (ts, cue)
            self._account_minute(key, ts, so)

        for key in obs.seats:
            fed: set[Behavior] = {Behavior.V02_ABSENCE}
            present = self._merged_presence(key, ts)
            last = self._seat_last.get(key, ts)
            self._seat_last[key] = ts
            if present:
                self._occupied_s[key] = self._occupied_s.get(key, 0.0) + min(1.0, ts - last)
            out += self._feed(
                ts, key, Behavior.V02_ABSENCE, self._absence_cue(key, present), obs.camera_id
            )
            for b, per_cam in self._latest.get(key, {}).items():
                if b in fed:
                    continue
                fed.add(b)
                fresh = [c for t, c in per_cam.values() if ts - t <= self.FRESH_S and c is not None]
                cue = max(fresh, key=lambda c: c.score) if fresh else None
                out += self._feed(ts, key, b, cue, obs.camera_id)
            for b in self._seat_behaviors.get(key, set()) - fed:  # vd V01: quan sát rời rạc
                out += self._idle(ts, key, b)
        # Ghế/camera không còn ai quan sát: cập nhật "mù" để giai đoạn đang mở tự đóng
        for key, behaviors in self._seat_behaviors.items():
            if (
                key in obs.seats
                or key == cam_key
                or ts - self._seat_last.get(key, ts) <= self.FRESH_S
            ):
                continue
            for b in behaviors:
                out += self._idle(ts, key, b)
        return out

    def _idle(self, ts: float, key: str, b: Behavior) -> list[RoomEmission]:
        m = self.machines[(key, b)]
        if not m.active:
            return []
        em = m.update(ts, None)
        return [self._wrap(em, key, None)] if em else []

    def _merged_presence(self, key: str, ts: float) -> bool | None:
        vals = [p for t, p, _ in self._present.get(key, {}).values() if ts - t <= self.FRESH_S]
        if any(v is True for v in vals):
            return True
        if any(v is False for v in vals):
            return False
        return None

    def _absence_cue(self, key: str, present: bool | None) -> Cue | None:
        seat = self.seats.get(key)
        if present is None or seat is None or seat.candidate_id is None:
            return None
        if seat.seat_assignment_id in self.permitted:
            return None  # đang rời phòng CÓ PHÉP
        if present:
            return Cue(0.0)
        if self._occupied_s.get(key, 0.0) < self.ARM_V02_S:
            return None  # chưa từng ngồi vào chỗ: vắng thi, không phải rời chỗ
        return Cue(1.0, {"reason": "seat_empty", "grace_s": self.policy.absence_grace_s})

    def identity_result(
        self, key: str, ts: float, match: bool | None, score: float | None
    ) -> list[RoomEmission]:
        sig = self._idt(key).record(ts, match, score, self.policy.face_match_threshold)
        if sig is None:
            return []
        feats = {
            "score": score if score is not None else -1.0,
            "threshold": self.policy.face_match_threshold,
            "streak": self._idt(key).streak,
        }
        return self._feed(ts, key, Behavior.V01_IDENTITY_MISMATCH, Cue(sig, feats))

    def close(self, ts: float) -> list[RoomEmission]:
        out = []
        for (k, _b), m in self.machines.items():
            em = m.force_end(ts)
            if em:
                out.append(self._wrap(em, k, None))
        return out

    # ── tổng hợp theo phút (Core chỉ lưu mức này — Phần IV.6) ────
    def _account_minute(self, key: str, ts: float, so: SeatObservation) -> None:
        seat = self.seats.get(key)
        if seat is None or seat.candidate_id is None or so.present is None:
            return
        start = ts - ts % 60
        mn = self._minutes.get(seat.candidate_id)
        if mn is None or mn.start != start:
            if mn is not None and mn.observed > 0:
                self._minute_rows.append(self._row(seat.candidate_id, mn))
            mn = self._minutes[seat.candidate_id] = _Minute(start)
        dt = 1.0
        mn.observed += dt
        if so.present:
            mn.present += dt
            if so.attention_off is not None:
                mn.posed += dt
                mn.off += dt if so.attention_off else 0.0

    def _row(self, cand: UUID, mn: _Minute) -> SignalMinute:
        return SignalMinute(
            session_id=self.config.session_id,
            candidate_id=cand,
            minute=to_dt(mn.start),
            present_ratio=round(min(1.0, mn.present / mn.observed), 4),
            attention_off_ratio=round(min(1.0, mn.off / mn.posed), 4) if mn.posed else 0.0,
            max_p=round(min(1.0, mn.max_p), 4),
            events=mn.events,
        )

    def drain_minutes(self, flush: bool = False) -> list[SignalMinute]:
        if flush:
            for cand, mn in list(self._minutes.items()):
                if mn.observed > 0:
                    self._minute_rows.append(self._row(cand, mn))
            self._minutes.clear()
        rows, self._minute_rows = self._minute_rows, []
        return rows
