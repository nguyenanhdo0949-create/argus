"""Hiệu chỉnh từ dữ liệu có nhãn (thay tham số "chuyên gia đặt" bằng tham số đo được).

1. **Hiệu chỉnh điểm tin cậy** detector/giai đoạn → xác suất thật: Platt (hồi quy logistic 1 biến) và
   isotonic; đo bằng ECE (expected calibration error) và biểu đồ độ tin cậy.
2. **Trọng số hợp nhất**: hồi quy logistic có điều chuẩn L2 trên số giai đoạn theo hành vi của từng
   thí sinh-phiên (y = có gian lận theo nhãn) ⇒ hệ số = LLR mỗi hành vi, chặn ≈ logit tỷ lệ nền.
3. **Chọn ngưỡng theo ngân sách cảnh báo sai**: quét ngưỡng trên điểm giai đoạn, giữ ngưỡng cho
   recall cao nhất mà FAPH ≤ ngân sách (giám thị chịu được bao nhiêu cảnh báo sai mỗi giờ).
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise
from typing import Any

import numpy as np
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression


@dataclass
class Platt:
    a: float
    b: float

    def __call__(self, s: np.ndarray) -> np.ndarray:
        return 1.0 / (1.0 + np.exp(-(self.a * np.asarray(s) + self.b)))


def fit_platt(scores: np.ndarray, labels: np.ndarray) -> Platt:
    m = LogisticRegression(C=1e6).fit(
        np.asarray(scores).reshape(-1, 1), np.asarray(labels).astype(int)
    )
    return Platt(float(m.coef_[0, 0]), float(m.intercept_[0]))


def fit_isotonic(scores: np.ndarray, labels: np.ndarray) -> IsotonicRegression:
    return IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0).fit(
        np.asarray(scores), np.asarray(labels).astype(float)
    )


def ece(
    probs: np.ndarray, labels: np.ndarray, bins: int = 10
) -> tuple[float, list[dict[str, float]]]:
    probs, labels = np.asarray(probs, float), np.asarray(labels, float)
    edges = np.linspace(0, 1, bins + 1)
    rows, total = [], 0.0
    for lo, hi in pairwise(edges):
        m = (probs >= lo) & (probs < hi if hi < 1 else probs <= hi)
        if not m.any():
            continue
        conf, acc = float(probs[m].mean()), float(labels[m].mean())
        total += m.mean() * abs(conf - acc)
        rows.append(
            {
                "lo": round(float(lo), 2),
                "hi": round(float(hi), 2),
                "n": int(m.sum()),
                "confidence": round(conf, 4),
                "accuracy": round(acc, 4),
            }
        )
    return round(float(total), 4), rows


def fusion_weights(
    counts: np.ndarray,
    y: np.ndarray,
    behaviors: list[str],
    c: float = 1.0,
    boot: int = 300,
    seed: int = 3,
) -> dict[str, Any]:
    """counts: (thí sinh-phiên × hành vi) số giai đoạn; y: 1 nếu thí sinh có gian lận (nhãn)."""
    x = np.log1p(np.asarray(counts, float))  # log(1+k): giai đoạn lặp lại tăng chứng cứ có giảm dần
    y = np.asarray(y).astype(int)
    model = LogisticRegression(C=c, max_iter=2000).fit(x, y)
    rng = np.random.default_rng(seed)
    bs = []
    for _ in range(boot):
        i = rng.integers(0, len(y), len(y))
        if len(set(y[i])) < 2:
            continue
        bs.append(LogisticRegression(C=c, max_iter=2000).fit(x[i], y[i]).coef_[0])
    arr = np.array(bs) if bs else np.full((1, len(behaviors)), np.nan)
    return {
        "intercept": round(float(model.intercept_[0]), 4),
        "base_rate_implied": round(float(1 / (1 + np.exp(-model.intercept_[0]))), 4),
        "log_lr": {b: round(float(model.coef_[0, k]), 4) for k, b in enumerate(behaviors)},
        "log_lr_ci95": {
            b: [
                round(float(np.nanpercentile(arr[:, k], 2.5)), 4),
                round(float(np.nanpercentile(arr[:, k], 97.5)), 4),
            ]
            for k, b in enumerate(behaviors)
        },
        "n": len(y),
    }


def threshold_curve(
    scored: list[tuple[float, bool]], n_positive: int, hours: float
) -> list[dict[str, float]]:
    """scored: (điểm, đúng?) của mọi giai đoạn dự đoán; n_positive: số nhãn dương; hours: giờ quan sát."""
    if not scored:
        return []
    out = []
    for t in sorted({round(s, 3) for s, _ in scored}):
        kept = [ok for s, ok in scored if s >= t]
        tp, fp = sum(kept), len(kept) - sum(kept)
        out.append(
            {
                "threshold": t,
                "recall": round(tp / n_positive, 4) if n_positive else float("nan"),
                "precision": round(tp / len(kept), 4) if kept else float("nan"),
                "faph": round(fp / hours, 4) if hours else float("nan"),
            }
        )
    return out


def choose_threshold(curve: list[dict[str, float]], faph_budget: float) -> dict[str, float] | None:
    feasible = [r for r in curve if r["faph"] <= faph_budget]
    if not feasible:
        return None
    return max(feasible, key=lambda r: (r["recall"], -r["threshold"]))
