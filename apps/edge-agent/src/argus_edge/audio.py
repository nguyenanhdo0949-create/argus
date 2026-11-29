"""Âm thanh tại Edge (Lớp L3): thu từ mảng mic → `argus_audio` → RoomEmission → DetectionEvent.

- Phòng thi (HALL/CBT): "talking"/"whisper" → V09 (trao đổi, thì thầm). Gắn ghế khi chùm hướng chỉ
  chứa ≤ `max_beam_seats` ghế; nhiều hơn ⇒ sự kiện cấp phòng kèm danh sách ghế trong chùm để giám thị
  quan sát. V09 là hành vi mềm: Core chỉ mở vụ việc khi P_c ≥ ngưỡng của hồ sơ chính sách.
- Thi từ xa (REMOTE): "second_voice"/"off_camera_speech" → V15 gắn thí sinh của phiên.

Quyền riêng tư: âm thanh thô chỉ nằm trong bộ đệm RAM của khối đang phân tích; không ghi đĩa, không gửi
đi. Chỉ phát hiện + đặc trưng số rời máy (Phần IV kế hoạch). Mặc định TẮT (`audio_enabled=false`).
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import TYPE_CHECKING
from uuid import UUID

import numpy as np
from argus_audio import ArrayPose, AudioFinding, HallAudioMonitor, MicArray
from argus_contracts import Behavior, EdgeSessionConfig, EventState
from argus_vision.pipeline import RoomEmission

if TYPE_CHECKING:
    from argus_edge.agent import RoomRuntime

log = logging.getLogger(__name__)

LOG_LR = {"talking": 1.0, "whisper": 1.4, "second_voice": 2.0, "off_camera_speech": 1.6}


def parse_array(spec: str) -> MicArray:
    """`circular:<số mic>:<bán kính m>` hoặc `linear:<số mic>:<khoảng cách m>`."""
    kind, n, size = [*spec.split(":"), "", ""][:3]
    if kind == "circular":
        return MicArray.circular(int(n or 4), float(size or 0.1))
    if kind == "linear":
        return MicArray.linear(int(n or 2), float(size or 0.08))
    raise ValueError(f"Mảng mic không hợp lệ: {spec}")


def parse_pose(spec: str) -> ArrayPose:
    """`x,y,hướng` (mét, mét, độ) trong hệ tọa độ sơ đồ phòng."""
    x, y, h = (float(v) for v in spec.split(","))
    return ArrayPose(x, y, h)


def parse_sector(spec: str | None) -> tuple[float, float] | None:
    if not spec:
        return None
    lo, hi = (float(v) for v in spec.split(","))
    return lo, hi


def finding_to_emission(
    f: AudioFinding,
    *,
    config: EdgeSessionConfig | None = None,
    candidate_id: UUID | None = None,
    max_beam_seats: int = 2,
) -> RoomEmission:
    behavior = (
        Behavior.V15_SECOND_VOICE
        if f.kind in ("second_voice", "off_camera_speech")
        else Behavior.V09_TALKING
    )
    seat = None
    if (
        behavior is Behavior.V09_TALKING
        and config is not None
        and 0 < len(f.seats) <= max_beam_seats
    ):
        seat = next((s for s in config.seats if s.label == f.seats[0][0]), None)
    features: dict[str, object] = {"source": "audio", "audio_kind": f.kind, **f.features}
    if f.azimuth_deg is not None:
        features["azimuth_deg"] = f.azimuth_deg
    if f.seats:
        features["beam_seats"] = ",".join(s for s, _ in f.seats[:6])
    return RoomEmission(
        behavior=behavior,
        state=EventState.ACTIVE,
        ts_start=f.start_s,
        ts_end=f.end_s,
        confidence=f.confidence,
        log_lr=LOG_LR[f.kind],
        p_candidate=f.confidence,
        features=features,
        episode=f"audio:{f.kind}:{f.start_s:.1f}",
        seat_key=seat.label if seat else None,
        seat_id=seat.seat_id if seat else None,
        seat_label=seat.label if seat else None,
        candidate_id=(seat.candidate_id if seat else None) or candidate_id,
    )


class MicSource:
    """Thu đa kênh liên tục qua `sounddevice` vào bộ đệm vòng RAM; `read(n)` trả (kênh, n) hoặc None."""

    def __init__(
        self, device: str | int | None, channels: int, fs: int = 16_000, buffer_s: float = 30.0
    ) -> None:
        import sounddevice as sd

        self._lock = threading.Lock()
        self._buf = np.zeros((channels, int(buffer_s * fs)), np.float32)
        self._w = 0  # tổng số mẫu đã ghi
        self._r = 0
        self.fs = fs
        self._stream = sd.InputStream(
            device=device,
            channels=channels,
            samplerate=fs,
            dtype="float32",
            callback=self._cb,
            blocksize=1024,
        )

    def _cb(self, data: np.ndarray, frames: int, _t: object, _status: object) -> None:
        with self._lock:
            n = self._buf.shape[1]
            idx = (self._w + np.arange(frames)) % n
            self._buf[:, idx] = data.T
            self._w += frames

    def start(self) -> None:
        self._stream.start()

    def stop(self) -> None:
        self._stream.stop()
        self._stream.close()

    def read(self, n: int) -> tuple[np.ndarray, float] | None:
        with self._lock:
            if self._w - self._r < n:
                return None
            self._r = max(self._r, self._w - self._buf.shape[1])  # chậm quá ⇒ bỏ phần đã bị ghi đè
            idx = (self._r + np.arange(n)) % self._buf.shape[1]
            out = self._buf[:, idx].copy()
            t_start = time.time() - (self._w - self._r) / self.fs
            self._r += n
        return out, t_start


class AudioWorker:
    """Luồng phân tích âm thanh của một phòng: mỗi khối `block_s` giây → HallAudioMonitor → emit."""

    def __init__(
        self,
        runtime: RoomRuntime,
        source: MicSource,
        monitor: HallAudioMonitor,
        *,
        block_s: float = 8.0,
        sink: Callable[[list[RoomEmission]], None] | None = None,
    ) -> None:
        self.rt, self.source, self.monitor, self.block_s = runtime, source, monitor, block_s
        self.sink = sink or (lambda ems: runtime.agent.emit(runtime, ems))
        self.thread: threading.Thread | None = None

    def start(self) -> None:
        self.source.start()
        self.thread = threading.Thread(target=self._loop, name="audio", daemon=True)
        self.thread.start()

    def close(self) -> None:
        if self.thread:
            self.thread.join(timeout=self.block_s + 5)
        self.source.stop()

    def _loop(self) -> None:
        n = int(self.block_s * self.source.fs)
        while not self.rt.stop.is_set():
            got = self.source.read(n)
            if got is None:
                self.rt.stop.wait(0.2)
                continue
            block, t0 = got
            try:
                found = self.monitor.analyze(block, t0=t0)
            except Exception:  # một khối lỗi không được làm dừng giám sát
                log.exception("Lỗi phân tích âm thanh")
                continue
            if found:
                self.sink([finding_to_emission(f, config=self.rt.config) for f in found])
