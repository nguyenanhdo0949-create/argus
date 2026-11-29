"""Giao thức cảm biến RF (apps/rf-sensor): mỗi dòng một JSON. Phân tích phòng thủ — dữ liệu đến từ
thiết bị ngoài nên mọi trường đều được kiểm kiểu/giới hạn; dòng hỏng bị bỏ qua, không làm dừng gateway.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

MAX_LINE = 16_384
MAX_OBS = 128
_ID = re.compile(r"^[0-9a-f]{16}$")

#: Mã công ty BLE (Bluetooth SIG Assigned Numbers) thường gặp ở thiết bị cá nhân
COMPANY_CLASS: dict[int, str] = {
    0x004C: "personal",  # Apple
    0x0075: "personal",  # Samsung Electronics
    0x00E0: "personal",  # Google
    0x027D: "personal",  # Huawei Technologies
    0x038F: "personal",  # Xiaomi
    0x0087: "wearable",  # Garmin International
    0x0006: "computer",  # Microsoft (Swift Pair, máy tính)
}


@dataclass(frozen=True)
class RfObs:
    kind: str  # "b" BLE | "w" Wi-Fi probe request
    id: str  # HMAC 64 bit (hex) — không phải MAC
    rssi: float  # trung bình dBm trong chu kỳ báo cáo
    rssi_max: int
    n: int
    company: int | None = None
    channel: int | None = None
    random_addr: bool = False

    @property
    def device_class(self) -> str:
        if self.kind == "w":
            return "wifi_client"  # chỉ thiết bị có Wi-Fi bật và đang quét mới gửi probe request
        return COMPANY_CLASS.get(self.company or -1, "unknown")


@dataclass(frozen=True)
class SensorReport:
    sensor: str
    t_ms: int
    salted: bool
    dropped: int
    obs: list[RfObs] = field(default_factory=list)


def _num(v: object, lo: float, hi: float) -> float | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return float(v) if lo <= v <= hi else None


def parse_line(line: str | bytes) -> SensorReport | dict[str, object] | None:
    """Báo cáo "rf" → SensorReport; thông điệp khác (hello/pong/salt_ok) → dict; dòng hỏng → None."""
    if isinstance(line, bytes):
        line = line.decode("utf-8", "replace")
    if not line or len(line) > MAX_LINE:
        return None
    try:
        msg = json.loads(line)
    except (json.JSONDecodeError, RecursionError):
        return None
    if not isinstance(msg, dict) or msg.get("v") != 1 or not isinstance(msg.get("sensor"), str):
        return None
    sensor = msg["sensor"][:32]
    if msg.get("type") != "rf":
        return {
            "type": str(msg.get("type", ""))[:16],
            "sensor": sensor,
            "fw": str(msg.get("fw", ""))[:16],
            "salted": bool(msg.get("salted")),
        }
    obs_raw = msg.get("obs")
    if not isinstance(obs_raw, list):
        return None
    obs: list[RfObs] = []
    for o in obs_raw[:MAX_OBS]:
        if (
            not isinstance(o, dict)
            or o.get("k") not in ("b", "w")
            or not isinstance(o.get("id"), str)
            or not _ID.match(o["id"])
        ):
            continue
        r, rm, n = (
            _num(o.get("r"), -127, 20),
            _num(o.get("rm"), -127, 20),
            _num(o.get("n"), 1, 65535),
        )
        if r is None or rm is None or n is None:
            continue
        c = _num(o.get("c"), 0, 0xFFFF)
        ch = _num(o.get("ch"), 1, 14)
        obs.append(
            RfObs(
                o["k"],
                o["id"],
                r,
                int(rm),
                int(n),
                int(c) if c is not None else None,
                int(ch) if ch is not None else None,
                bool(o.get("ra")),
            )
        )
    t = _num(msg.get("t"), 0, 2**32)
    drop = _num(msg.get("drop"), 0, 2**32)
    return SensorReport(sensor, int(t or 0), bool(msg.get("salted")), int(drop or 0), obs)
