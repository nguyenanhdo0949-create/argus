"""Theo dõi thiết bị vô tuyến trong phòng thi và quyết định cảnh báo V18.

Hai cơ chế bổ sung nhau:
1. **Thiết bị bền vững gần ghế**: định danh (HMAC theo ca) xuất hiện liên tục ≥ `min_persist_s`, không
   thuộc nền (thấy trước giờ thi), không nằm trong vùng bỏ qua (bàn nộp điện thoại, bàn giám thị) ⇒
   định vị (≥ 3 cảm biến) + Kalman ⇒ ghế gần nhất trong `max_seat_dist_m` ⇒ V18 gắn ghế; không đủ cảm
   biến để định vị ⇒ V18 cấp phòng.
2. **Tăng đột biến hoạt động** (delta so với nền): số định danh khác nhau mỗi phút (BLE thiết bị cá
   nhân + Wi-Fi probe) vượt μ + max(3σ, 3) của các phút nền trong 2 phút liên tiếp ⇒ V18 cấp phòng.
   Bắt được điện thoại đổi MAC ngẫu nhiên liên tục (định danh ngắn hạn không đủ bền cho cơ chế 1).

Giới hạn: điện thoại tắt nguồn/chế độ máy bay không phát gì ⇒ không phát hiện được; RSSI trong phòng
dao động mạnh (người che chắn, đa đường) ⇒ vị trí chỉ đủ chỉ ra VÙNG 2–3 ghế, giám thị xác minh tại chỗ.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np

from argus_rf.locate import Kalman2D, PathLoss, locate, nearest_seats
from argus_rf.protocol import SensorReport

PERSONAL = {"personal", "wearable", "wifi_client", "unknown"}


@dataclass
class Track:
    id: str
    kind: str
    device_class: str
    first_seen: float
    last_seen: float
    reports: int = 0
    rssi: dict[str, tuple[float, float]] = field(
        default_factory=dict
    )  # cảm biến → (RSSI làm mượt, thời điểm)
    kf: Kalman2D | None = None
    emitted_seat: str | None = None
    emitted: bool = False


@dataclass
class RfFinding:
    kind: str  # "device" | "surge"
    start_s: float
    end_s: float
    confidence: float
    device_id: str | None = None
    device_class: str | None = None
    seat: str | None = None
    candidates: list[tuple[str, float]] = field(default_factory=list)
    xy: tuple[float, float] | None = None
    sigma_m: float | None = None
    features: dict[str, float | int | str] = field(default_factory=dict)


class RfTracker:
    def __init__(
        self,
        sensors: dict[str, tuple[float, float]],
        model: PathLoss,
        seats: list[tuple[str, float, float]],
        *,
        bounds: tuple[float, float, float, float] | None = None,
        ignore_zones: list[tuple[float, float, float, float]] | None = None,
        min_persist_s: float = 60.0,
        min_reports: int = 20,
        ema_alpha: float = 0.3,
        stale_s: float = 10.0,
        max_seat_dist_m: float = 1.5,
        max_sigma_m: float = 2.5,
        static_sigma_m: float = 1.0,
        rssi_floor_dbm: float = -92.0,
    ) -> None:
        self.sensors, self.model, self.seats = sensors, model, seats
        self.bounds, self.ignore_zones = bounds, ignore_zones or []
        self.min_persist_s, self.min_reports = min_persist_s, min_reports
        self.alpha, self.stale_s = ema_alpha, stale_s
        self.max_seat_dist_m, self.max_sigma_m, self.rssi_floor = (
            max_seat_dist_m,
            max_sigma_m,
            rssi_floor_dbm,
        )
        # Che khuất tĩnh của từng liên kết không giảm khi lấy trung bình theo thời gian ⇒ cộng sai số
        # nền này vào độ bất định Kalman (mô phỏng: sai số thật trung vị ~1 m khi Kalman báo ~0,5 m)
        self.static_sigma_m = static_sigma_m
        self.tracks: dict[str, Track] = {}
        self.baseline: set[str] = set()
        self.baseline_phase = False
        self._minute_ids: dict[int, set[str]] = defaultdict(set)
        self._baseline_minutes: list[int] = []
        self._surge_run = 0
        self._last_surge_minute: int | None = None
        self._baseline_start: int | None = None

    # ── Nạp dữ liệu ──
    def ingest(self, report: SensorReport, t: float) -> None:
        if report.sensor not in self.sensors:
            return
        minute = int(t // 60)
        for o in report.obs:
            if o.rssi < self.rssi_floor:
                continue
            if o.device_class in PERSONAL:
                self._minute_ids[minute].add(o.id)
            if self.baseline_phase:
                self.baseline.add(o.id)
            tr = self.tracks.get(o.id)
            if tr is None:
                tr = self.tracks[o.id] = Track(o.id, o.kind, o.device_class, t, t)
            prev = tr.rssi.get(report.sensor)
            if prev is None or t - prev[1] > self.stale_s:
                rssi = o.rssi
            else:
                rssi = (1 - self.alpha) * prev[0] + self.alpha * o.rssi
            tr.rssi[report.sensor] = (rssi, t)
            tr.last_seen = max(tr.last_seen, t)
            tr.reports += 1
            if o.device_class != "unknown":
                tr.device_class = o.device_class

    def set_baseline_phase(self, on: bool, t: float | None = None) -> None:
        """Bật trước giờ thi (phòng chưa có thí sinh): mọi định danh thấy được coi là nền.

        Các phút nền tính cả phút KHÔNG thấy thiết bị nào (số đếm 0) — nền yên tĩnh là thông tin.
        """
        if on and not self.baseline_phase and t is not None:
            self._baseline_start = int(t // 60)
        if self.baseline_phase and not on and t is not None and self._baseline_start is not None:
            self._baseline_minutes = list(range(self._baseline_start, int(t // 60)))
        self.baseline_phase = on

    # ── Quyết định ──
    def _in_ignore_zone(self, x: float, y: float) -> bool:
        return any(x0 <= x <= x1 and y0 <= y <= y1 for x0, y0, x1, y1 in self.ignore_zones)

    def step(self, t: float) -> list[RfFinding]:
        out: list[RfFinding] = []
        if self.baseline_phase:
            return out
        for tr in list(self.tracks.values()):
            if t - tr.last_seen > 300:  # quên thiết bị đã biến mất 5 phút
                del self.tracks[tr.id]
                continue
            if tr.id in self.baseline or t - tr.last_seen > self.stale_s:
                continue
            recent = {s: v for s, (v, ts) in tr.rssi.items() if t - ts <= self.stale_s}
            fix = locate(self.sensors, recent, self.model, self.bounds)
            if fix is not None:
                if tr.kf is None:
                    tr.kf = Kalman2D(fix.x, fix.y, fix.cov)
                    tr.kf.t = t
                else:
                    tr.kf.update(fix, t)
            persist = tr.last_seen - tr.first_seen
            if persist < self.min_persist_s or tr.reports < self.min_reports:
                continue
            xy = tuple(tr.kf.x) if tr.kf is not None else None
            sigma = (
                float(np.hypot(tr.kf.sigma_m, self.static_sigma_m)) if tr.kf is not None else None
            )
            if xy is not None and self._in_ignore_zone(*xy):
                continue
            cands = nearest_seats(xy, self.seats, 3) if xy is not None else []
            seat = (
                cands[0][0]
                if cands
                and cands[0][1] <= self.max_seat_dist_m
                and sigma is not None
                and sigma <= self.max_sigma_m
                else None
            )
            if tr.emitted and seat == tr.emitted_seat:
                continue
            klass = {"personal": 0.15, "wearable": 0.1, "wifi_client": 0.1}.get(
                tr.device_class, 0.0
            )
            conf = 0.5 + klass + 0.15 * min(1.0, persist / 300) + (0.1 if seat else 0.0)
            out.append(
                RfFinding(
                    "device",
                    tr.first_seen,
                    t,
                    round(min(0.9, conf), 3),
                    tr.id,
                    tr.device_class,
                    seat,
                    [(s, round(d, 2)) for s, d in cands],
                    (round(xy[0], 2), round(xy[1], 2)) if xy is not None else None,
                    round(sigma, 2) if sigma is not None else None,
                    {
                        "persist_s": round(persist, 1),
                        "reports": tr.reports,
                        "sensors": len(recent),
                        "radio": tr.kind,
                    },
                )
            )
            tr.emitted, tr.emitted_seat = True, seat
        out += self._surge(t)
        return out

    def _surge(self, t: float) -> list[RfFinding]:
        done = int(t // 60) - 1  # chỉ xét phút đã trọn, mỗi phút một lần
        if done == self._last_surge_minute or len(self._baseline_minutes) < 3:
            return []
        keep = set(self._baseline_minutes)
        for m in [m for m in self._minute_ids if m < done - 30 and m not in keep]:
            del self._minute_ids[m]  # giới hạn bộ nhớ
        base = np.array([len(self._minute_ids.get(m, ())) for m in self._baseline_minutes], float)
        thr = base.mean() + max(3 * base.std(ddof=1), 3.0)
        count = len(self._minute_ids.get(done, ()))
        self._last_surge_minute = done
        self._surge_run = self._surge_run + 1 if count >= thr else 0
        if self._surge_run != 2:  # báo một lần khi đủ 2 phút liên tiếp
            return []
        return [
            RfFinding(
                "surge",
                (done - 1) * 60.0,
                (done + 1) * 60.0,
                0.6,
                features={
                    "ids_per_min": count,
                    "baseline_mean": round(float(base.mean()), 2),
                    "threshold": round(float(thr), 2),
                },
            )
        ]
