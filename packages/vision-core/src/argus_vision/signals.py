"""Máy trạng thái hành vi có trễ (hysteresis) — biến chuỗi điểm tín hiệu 0..1 thành sự kiện.

Khắc phục lỗi v1 (đếm theo khung hình, nhấp nháy cảnh báo):
- Làm mượt EMA với hằng số thời gian τ (giây): α = 1 − e^(−Δt/τ) — đúng với FPS bất kỳ.
- Bật khi tín hiệu ≥ θ_on LIÊN TỤC trong t_on giây; tắt khi < θ_off liên tục t_off giây (θ_off < θ_on).
- Phát ACTIVE (kèm thời điểm khởi phát thật), UPDATED định kỳ, ENDED (kèm thời điểm kết thúc thật).
- Mất quan sát (ghế bị che/ra khỏi khung) quá `stale_s` ⇒ không mở giai đoạn mới; giai đoạn đang
  mở được đóng dần như tín hiệu 0 — không bao giờ "đoán" hành vi khi không nhìn thấy.
"""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from argus_contracts import Behavior, BehaviorParams, EventState


class Phase(StrEnum):
    IDLE = "IDLE"
    PENDING = "PENDING"
    ACTIVE = "ACTIVE"
    RELEASING = "RELEASING"


@dataclass(slots=True)
class Cue:
    score: float
    features: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class Emission:
    behavior: Behavior
    state: EventState
    ts_start: float
    ts_end: float | None
    confidence: float
    episode: str
    features: dict[str, Any]
    duration_s: float


class BehaviorMachine:
    def __init__(
        self,
        behavior: Behavior,
        params: BehaviorParams,
        update_every_s: float = 15.0,
        stale_s: float = 5.0,
        tau_s: float | None = None,
    ) -> None:
        self.behavior, self.p = behavior, params
        self.update_every_s, self.stale_s = update_every_s, stale_s
        self.tau = tau_s if tau_s is not None else min(0.6, max(0.15, 0.25 * params.t_on))
        self.phase = Phase.IDLE
        self.s = 0.0
        self._last_ts: float | None = None
        self._last_obs: float | None = None
        self._onset = 0.0
        self._release_at = 0.0
        self._last_emit = 0.0
        self._peak = 0.0
        self._sum = 0.0
        self._n = 0
        self._features: dict[str, Any] = {}
        self._episode = ""

    @property
    def active(self) -> bool:
        return self.phase in (Phase.ACTIVE, Phase.RELEASING)

    def update(self, ts: float, cue: Cue | None) -> Emission | None:
        dt = 0.0 if self._last_ts is None else max(0.0, ts - self._last_ts)
        self._last_ts = ts
        observed = cue is not None
        if cue is not None:
            self._last_obs = ts
            x = float(min(1.0, max(0.0, cue.score)))
        else:
            stale = self._last_obs is None or ts - self._last_obs > self.stale_s
            if not stale:
                return None  # giữ nguyên trạng thái trong khoảng mù ngắn
            x = 0.0
        alpha = 1.0 - math.exp(-dt / self.tau) if dt > 0 else 1.0
        self.s += alpha * (x - self.s)

        if self.phase is Phase.IDLE:
            if observed and self.s >= self.p.theta_on:
                self.phase, self._onset = Phase.PENDING, ts
                self._peak, self._sum, self._n = self.s, 0.0, 0
                self._features = dict(cue.features) if cue else {}
            if self.phase is not Phase.PENDING or self.p.t_on > 0:
                return None
        if self.phase is Phase.PENDING:
            if self.s < self.p.theta_on or not observed:
                self.phase = Phase.IDLE
                return None
            self._track(cue)
            if ts - self._onset >= self.p.t_on:
                self.phase = Phase.ACTIVE
                self._episode = uuid.uuid4().hex
                self._last_emit = ts
                return self._emit(EventState.ACTIVE, ts, None)
            return None
        if self.phase is Phase.ACTIVE:
            self._track(cue)
            if self.s < self.p.theta_off:
                self.phase, self._release_at = Phase.RELEASING, ts
                return None
            if ts - self._last_emit >= self.update_every_s:
                self._last_emit = ts
                return self._emit(EventState.UPDATED, ts, None)
            return None
        # RELEASING
        if self.s >= self.p.theta_off:
            self.phase = Phase.ACTIVE
            self._track(cue)
            return None
        if ts - self._release_at >= self.p.t_off:
            self.phase = Phase.IDLE
            return self._emit(EventState.ENDED, ts, self._release_at)
        return None

    def force_end(self, ts: float) -> Emission | None:
        """Kết thúc giai đoạn đang mở (dừng ca, mất camera lâu, tắt Edge)."""
        if not self.active:
            self.phase = Phase.IDLE
            return None
        end = self._release_at if self.phase is Phase.RELEASING else ts
        self.phase = Phase.IDLE
        return self._emit(EventState.ENDED, ts, end)

    def _track(self, cue: Cue | None) -> None:
        self._sum += self.s
        self._n += 1
        if self.s >= self._peak:
            self._peak = self.s
            if cue is not None and cue.features:
                self._features = dict(cue.features)

    def _emit(self, state: EventState, ts: float, ts_end: float | None) -> Emission:
        end = ts_end if ts_end is not None else ts
        feats = {
            **self._features,
            "peak": round(self._peak, 3),
            "mean": round(self._sum / self._n, 3) if self._n else round(self.s, 3),
            "duration_s": round(max(0.0, end - self._onset), 2),
        }
        return Emission(
            behavior=self.behavior,
            state=state,
            ts_start=self._onset,
            ts_end=ts_end,
            confidence=round(min(1.0, self._peak), 4),
            episode=self._episode,
            features=feats,
            duration_s=max(0.0, end - self._onset),
        )
