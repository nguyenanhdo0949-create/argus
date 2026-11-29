"""Mô phỏng môi trường vô tuyến của phòng thi để kiểm thử/đánh giá tái lập (không cần phần cứng).

RSSI báo cáo mỗi giây của một liên kết (thiết bị → cảm biến) =
  P0 − 10·n·log10(d) + che khuất tĩnh của liên kết N(0, σ_link) + suy hao cơ thể/túi của thiết bị
  + trung bình của k gói với fading nhanh N(0, σ_fast) mỗi gói (k ~ Poisson theo tần suất quảng bá),
cắt theo ngưỡng thu −95 dBm.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

import numpy as np

from argus_rf.locate import PathLoss
from argus_rf.protocol import RfObs, SensorReport


@dataclass
class SimDevice:
    x: float
    y: float
    kind: str = "b"
    company: int | None = 0x004C
    adv_per_s: float = 4.0
    body_loss_db: float = 6.0
    rotate_s: float | None = None  # đổi định danh định kỳ (MAC ngẫu nhiên)
    name: str = ""
    link_shadow: dict[str, float] = field(default_factory=dict)

    def ident(self, t: float, salt: str) -> str:
        epoch = int(t // self.rotate_s) if self.rotate_s else 0
        return hashlib.sha256(f"{salt}|{self.name}|{epoch}".encode()).hexdigest()[:16]


@dataclass
class RfScene:
    sensors: dict[str, tuple[float, float]]
    devices: list[SimDevice]
    model: PathLoss = field(default_factory=PathLoss)
    sigma_link_db: float = 3.0
    sigma_fast_db: float = 4.0
    floor_dbm: float = -95.0
    salt: str = "ca-thi"

    def reports(self, t: float, rng: np.random.Generator) -> list[SensorReport]:
        out = []
        for sid, (sx, sy) in self.sensors.items():
            obs = []
            for dev in self.devices:
                k = int(rng.poisson(dev.adv_per_s))
                if k == 0:
                    continue
                if sid not in dev.link_shadow:
                    dev.link_shadow[sid] = float(rng.normal(0, self.sigma_link_db))
                mean = (
                    float(self.model.rssi(np.hypot(dev.x - sx, dev.y - sy)))
                    - dev.body_loss_db
                    + dev.link_shadow[sid]
                )
                pk = mean + rng.normal(0, self.sigma_fast_db, k)
                pk = pk[pk >= self.floor_dbm]
                if len(pk) == 0:
                    continue
                obs.append(
                    RfObs(
                        dev.kind,
                        dev.ident(t, self.salt),
                        round(float(pk.mean()), 1),
                        round(float(pk.max())),
                        len(pk),
                        dev.company if dev.kind == "b" else None,
                        6 if dev.kind == "w" else None,
                        dev.rotate_s is not None,
                    )
                )
            out.append(SensorReport(sid, int(t * 1000), True, 0, obs))
        return out


def corner_sensors(
    width: float = 8.0, depth: float = 7.0, inset: float = 0.3, n: int = 4
) -> dict[str, tuple[float, float]]:
    pts = [
        (inset, inset),
        (width - inset, inset),
        (width - inset, depth - inset),
        (inset, depth - inset),
    ]
    if n == 3:
        pts = [(inset, inset), (width - inset, inset), (width / 2, depth - inset)]
    return {f"rf-{i + 1:02d}": p for i, p in enumerate(pts[:n])}
