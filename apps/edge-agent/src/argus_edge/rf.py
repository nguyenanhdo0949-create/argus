"""Gateway vô tuyến tại Edge (Lớp L4): cảm biến ESP32 → `argus_rf` → RoomEmission (V18) → Core.

- Nguồn dòng: USB nối tiếp (pyserial, tùy chọn), UDP, hoặc tệp ghi (phát lại/kiểm thử).
- Đầu ca: phát MUỐI ngẫu nhiên chung cho mọi cảm biến trong phòng ⇒ cùng một thiết bị có cùng định danh
  ở mọi cảm biến (định vị được) nhưng không liên kết được giữa các ca thi (không theo dõi người dài hạn).
- Trước giờ bắt đầu ca: giai đoạn NỀN (thiết bị của phòng/giám thị được ghi nhận, không cảnh báo).
- V18 là hành vi mềm: Core chỉ mở vụ việc khi P_c ≥ ngưỡng; vị trí chỉ khoanh vùng 2–3 ghế để giám thị
  xác minh — không bao giờ tự kết luận vi phạm.
"""

from __future__ import annotations

import collections
import logging
import secrets
import socket
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from argus_contracts import Behavior, EdgeSessionConfig, EventState
from argus_rf import PathLoss, RfFinding, RfTracker, SensorReport, parse_line
from argus_vision.pipeline import RoomEmission

if TYPE_CHECKING:
    from argus_edge.agent import RoomRuntime

log = logging.getLogger(__name__)


class LineSource(Protocol):
    def start(self) -> None: ...

    def stop(self) -> None: ...

    def lines(self) -> list[tuple[float, str]]: ...

    def send(self, line: str) -> None: ...


class SerialSource:
    """Một cảm biến cắm USB; đọc dòng trong luồng riêng (pyserial — cài thêm: pip install pyserial)."""

    def __init__(self, port: str, baud: int = 921_600) -> None:
        import serial

        self._ser = serial.Serial(port, baud, timeout=0.5)
        self._buf: collections.deque[tuple[float, str]] = collections.deque(maxlen=5000)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name=f"rf-{port}", daemon=True)

    def _loop(self) -> None:
        while not self._stop.is_set():
            raw = self._ser.readline()
            if raw:
                self._buf.append((time.time(), raw.decode("utf-8", "replace").strip()))

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2)
        self._ser.close()

    def lines(self) -> list[tuple[float, str]]:
        out = []
        while self._buf:
            out.append(self._buf.popleft())
        return out

    def send(self, line: str) -> None:
        self._ser.write((line + "\n").encode())


class UdpSource:
    """Cảm biến gửi báo cáo qua UDP (biến thể firmware có Wi-Fi STA). Không gửi lệnh ngược được."""

    def __init__(self, port: int, host: str = "127.0.0.1") -> None:
        """host mặc định chỉ localhost; đặt IP card mạng LAN phòng thi (rf_udp_host) khi cảm biến gửi qua Wi-Fi."""
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.bind((host, port))
        self._sock.settimeout(0.2)
        self._buf: collections.deque[tuple[float, str]] = collections.deque(maxlen=5000)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="rf-udp", daemon=True)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                data, _ = self._sock.recvfrom(65_535)
            except TimeoutError:
                continue
            except OSError:
                break
            now = time.time()
            for line in data.decode("utf-8", "replace").splitlines():
                self._buf.append((now, line.strip()))

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._sock.close()
        self._thread.join(timeout=2)

    def lines(self) -> list[tuple[float, str]]:
        out = []
        while self._buf:
            out.append(self._buf.popleft())
        return out

    def send(self, line: str) -> None:
        return None


class FileSource:
    """Tệp ghi `<epoch giây>\\t<dòng JSON>` (từ `argus-edge rf-sim` hoặc ghi lại tại hiện trường)."""

    def __init__(self, path: Path) -> None:
        self._rows: list[tuple[float, str]] = []
        for raw in path.read_text("utf-8").splitlines():
            t, _, line = raw.partition("\t")
            try:
                self._rows.append((float(t), line))
            except ValueError:
                continue

    def start(self) -> None:
        return None

    def stop(self) -> None:
        return None

    def lines(self) -> list[tuple[float, str]]:
        out, self._rows = self._rows, []
        return out

    def send(self, line: str) -> None:
        return None


def parse_xy(spec: str) -> tuple[float, float]:
    x, y = (float(v) for v in spec.split(","))
    return x, y


def parse_rect(spec: str) -> tuple[float, float, float, float]:
    x0, y0, x1, y1 = (float(v) for v in spec.split(","))
    return min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)


def room_bounds(
    config: EdgeSessionConfig, margin_m: float = 1.5
) -> tuple[float, float, float, float]:
    xs, ys = [s.x_m for s in config.seats], [s.y_m for s in config.seats]
    return min(xs) - margin_m, min(ys) - margin_m, max(xs) + margin_m, max(ys) + margin_m


def finding_to_emission(f: RfFinding, config: EdgeSessionConfig | None) -> RoomEmission:
    seat = (
        next((s for s in config.seats if s.label == f.seat), None)
        if config is not None and f.seat
        else None
    )
    features: dict[str, object] = {"source": "rf", "rf_kind": f.kind, **f.features}
    if f.device_class:
        features["device_class"] = f.device_class
    if f.xy is not None:
        features["x_m"], features["y_m"] = f.xy
    if f.sigma_m is not None:
        features["sigma_m"] = f.sigma_m
    if f.candidates:
        features["near_seats"] = ",".join(s for s, _ in f.candidates)
    return RoomEmission(
        behavior=Behavior.V18_RF_ANOMALY,
        state=EventState.ACTIVE,
        ts_start=f.start_s,
        ts_end=f.end_s,
        confidence=f.confidence,
        log_lr=1.2 if f.kind == "device" else 0.8,
        p_candidate=f.confidence,
        features=features,
        episode=f"rf:{f.kind}:{f.device_id or int(f.start_s)}",
        seat_key=seat.label if seat else None,
        seat_id=seat.seat_id if seat else None,
        seat_label=seat.label if seat else None,
        candidate_id=seat.candidate_id if seat else None,
    )


class RfGateway:
    def __init__(
        self,
        runtime: RoomRuntime | None,
        config: EdgeSessionConfig,
        sources: list[LineSource],
        tracker: RfTracker,
        *,
        sink: Callable[[list[RoomEmission]], None] | None = None,
        clock: Callable[[], float] = time.time,
        step_s: float = 1.0,
    ) -> None:
        self.rt, self.config, self.sources, self.tracker = runtime, config, sources, tracker
        if sink is None:
            if runtime is None:
                raise ValueError("Cần runtime hoặc sink")
            rt = runtime

            def sink(ems: list[RoomEmission]) -> None:
                rt.agent.emit(rt, ems)

        self.sink = sink
        self.clock, self.step_s = clock, step_s
        self.salt = secrets.token_hex(32)  # 256 bit, mới cho mỗi ca thi
        self.sensors_seen: dict[str, str] = {}  # cảm biến → phiên bản firmware
        self.stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        for s in self.sources:
            s.start()
            s.send(f'{{"cmd":"salt","v":"{self.salt}"}}')
        self._thread = threading.Thread(target=self._loop, name="rf", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self.stop.set()
        if self._thread:
            self._thread.join(timeout=5)
        for s in self.sources:
            s.stop()

    def pump(self, now: float) -> list[RoomEmission]:
        """Một bước xử lý (đồng bộ) — dùng cho luồng nền và phát lại tệp."""
        self.tracker.set_baseline_phase(now < self.config.starts_at.timestamp(), now)
        for src in self.sources:
            for t_rx, line in src.lines():
                msg = parse_line(line)
                if isinstance(msg, SensorReport):
                    self.tracker.ingest(msg, t_rx)
                elif isinstance(msg, dict) and msg.get("type") in ("hello", "pong", "salt_ok"):
                    self.sensors_seen[str(msg["sensor"])] = str(msg.get("fw", ""))
                    if (
                        msg.get("type") == "hello"
                    ):  # cảm biến vừa khởi động lại ⇒ gửi lại muối của ca
                        src.send(f'{{"cmd":"salt","v":"{self.salt}"}}')
        return [finding_to_emission(f, self.config) for f in self.tracker.step(now)]

    def _loop(self) -> None:
        while not self.stop.is_set():
            ems = self.pump(self.clock())
            if ems:
                self.sink(ems)
            self.stop.wait(self.step_s)


def build_tracker(
    config: EdgeSessionConfig,
    sensors: dict[str, tuple[float, float]],
    *,
    p0: float,
    n: float,
    ignore: list[str],
) -> RfTracker:
    return RfTracker(
        sensors,
        PathLoss(p0, n),
        [(s.label, s.x_m, s.y_m) for s in config.seats],
        bounds=room_bounds(config),
        ignore_zones=[parse_rect(z) for z in ignore],
    )


def replay_capture(path: Path, config: EdgeSessionConfig, tracker: RfTracker) -> list[RoomEmission]:
    """Phát lại tệp ghi theo đúng thời gian ghi: nạp các dòng của từng giây rồi bước bộ theo dõi."""
    rows = sorted(FileSource(path).lines())
    if not rows:
        return []
    out: list[RoomEmission] = []
    i = 0
    t = float(int(rows[0][0]))
    while i < len(rows):
        tracker.set_baseline_phase(t < config.starts_at.timestamp(), t)
        while i < len(rows) and rows[i][0] < t + 1.0:
            msg = parse_line(rows[i][1])
            if isinstance(msg, SensorReport):
                tracker.ingest(msg, rows[i][0])
            i += 1
        out += [finding_to_emission(f, config) for f in tracker.step(t)]
        t += 1.0
    return out
