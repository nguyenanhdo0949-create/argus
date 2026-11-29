"""Hợp nhất bằng chứng theo log-odds có bán rã (Phần V.2.f của kế hoạch).

    logit P_c(t) = logit(π) + Σ_i  w_b · a_c,b · LLR_b · g(conf_i) · 2^(−(t − t_i)/h_b)

- π: tỷ lệ nền (policy.base_rate); LLR_b: tỷ số hợp lý log của hành vi b (hiệu chỉnh ở P4);
- w_b: trọng số chính sách; a_c,b: hệ số điều chỉnh cho thí sinh có nhu cầu đặc biệt (accommodation);
- g(conf) = clip((conf − θ_off)/(1 − θ_off), 0.2, 1): độ tin cậy của giai đoạn;
- 2^(−Δt/h_b): bằng chứng cũ phai dần theo chu kỳ bán rã riêng từng hành vi.
Mỗi giai đoạn đóng góp đầy đủ khi ACTIVE; mỗi UPDATED (hành vi kéo dài) góp thêm 25% — tối đa 4 lần,
để "kéo dài" có giá trị nhưng không tăng vô hạn. Tổng log-odds bị chặn ±LOGIT_CAP.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from argus_contracts import BehaviorParams, EventState

LOGIT_CAP = 12.0
UPDATE_SHARE = 0.25
MAX_UPDATES = 4


def logit(p: float) -> float:
    p = min(max(p, 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def sigmoid(x: float) -> float:
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-x))
    e = math.exp(x)
    return e / (1.0 + e)


def event_llr(params: BehaviorParams, confidence: float, accommodation: float = 1.0) -> float:
    g = (confidence - params.theta_off) / max(1e-6, 1.0 - params.theta_off)
    g = min(1.0, max(0.2, g))
    return float(params.log_lr * params.weight * accommodation * g)


@dataclass
class _Contribution:
    ts: float
    llr: float
    half_life_s: float


@dataclass
class CandidateEvidence:
    base_rate: float
    items: list[_Contribution] = field(default_factory=list)
    updates: dict[str, int] = field(default_factory=dict)

    def add(
        self,
        ts: float,
        state: EventState,
        params: BehaviorParams,
        confidence: float,
        episode: str,
        accommodation: float = 1.0,
    ) -> float:
        """Thêm đóng góp của một phát xạ; trả LLR đã cộng (0 nếu không cộng)."""
        llr = event_llr(params, confidence, accommodation)
        if state is EventState.ACTIVE:
            share = 1.0
        elif state is EventState.UPDATED and self.updates.get(episode, 0) < MAX_UPDATES:
            self.updates[episode] = self.updates.get(episode, 0) + 1
            share = UPDATE_SHARE
        else:
            return 0.0
        self.items.append(_Contribution(ts, llr * share, params.half_life_s))
        return llr * share

    def logit(self, ts: float) -> float:
        total = logit(self.base_rate)
        keep = []
        for c in self.items:
            w = 2.0 ** (-max(0.0, ts - c.ts) / c.half_life_s)
            if abs(c.llr * w) >= 0.01:
                keep.append(c)
                total += c.llr * w
        self.items = keep
        return max(-LOGIT_CAP, min(LOGIT_CAP, total))

    def p(self, ts: float) -> float:
        return sigmoid(self.logit(ts))
