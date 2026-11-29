"""Phát hiện thông đồng hậu kiểm (Phần VI.9) — biến thể đối xứng của chỉ số ω (Wollack, 1997).

Với mỗi cặp (i, j) (sau khi QUY ĐỔI mọi mã đề về đề gốc):
  M_ij = số câu chọn trùng phương án,  W_ij = số câu chọn trùng phương án SAI
  P_i(o|q): xác suất thí sinh i chọn phương án o ở câu q, CÓ ĐIỀU KIỆN THEO NĂNG LỰC CỦA CHÍNH i —
            ước lượng bằng đường cong phương án làm trơn kernel theo tổng điểm (IRT phi tham số kiểu
            TestGraf, Ramsay 1991), loại chính i ra (leave-one-out), băng thông h = 1.1·σ·n^(−1/5)
  E[M_ij]  = Σ_q Σ_o P_i(o|q)·P_j(o|q)        Var[M_ij] = Σ_q p_q(1 − p_q),  p_q = Σ_o P_i(o|q)·P_j(o|q)
  ω_ij     = (M_ij − E[M_ij]) / √Var[M_ij]  ≈ N(0, 1) dưới giả thuyết làm bài độc lập
  ω^W_ij   = cùng công thức nhưng chỉ trên các phương án SAI (bằng chứng mạnh hơn câu đúng trùng)
p-value một phía của ω → hiệu chỉnh Benjamini–Hochberg (kiểm soát FDR) trên tập cặp được kiểm định.

Lưu ý về độ nhạy (đã kiểm chứng bằng mô phỏng): kiểm định ĐỒNG THỜI mọi cặp (~n²/2) đòi z rất cao
mới vượt ngưỡng FDR; vì vậy nên giới hạn `pair_mask` vào các cặp ngồi kề nhau/cùng phòng (giả thuyết
có cơ sở không gian) — số phép kiểm định giảm hàng chục lần, độ nhạy tăng tương ứng. Danh sách luôn
được xếp hạng theo ω để con người xem xét, kể cả khi chưa cặp nào vượt ngưỡng.

Ghi chú khoa học: Wollack dùng mô hình đáp ứng định danh (NRM, IRT tham số) và dạng bất đối xứng
"người chép → người bị chép". Ở đây dùng ước lượng phi tham số và dạng đối xứng để không phải ước
lượng tham số IRT — kết quả là CHỈ BÁO để con người xem xét, không phải kết luận.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import networkx as nx
import numpy as np
import numpy.typing as npt
from scipy.stats import norm

IntArr = npt.NDArray[np.int64]
FloatArr = npt.NDArray[np.float64]


@dataclass(frozen=True)
class PairFinding:
    a: str
    b: str
    matches: int
    wrong_matches: int
    both_answered: int
    expected: float
    omega: float
    p_value: float
    q_value: float
    flagged: bool
    omega_wrong: float = 0.0


@dataclass
class CollusionResult:
    findings: list[PairFinding]
    n_candidates: int
    n_questions: int
    pairs_tested: int
    alpha: float
    params: dict[str, Any] = field(default_factory=dict)

    @property
    def flagged(self) -> list[PairFinding]:
        return [f for f in self.findings if f.flagged]


def canonicalize(
    answers: list[int], question_order: list[int] | None, option_maps: list[list[int]] | None
) -> list[int]:
    """Quy đổi đáp án của một mã đề về thứ tự câu & phương án của đề gốc.

    question_order[i] = chỉ số câu gốc của câu thứ i trong mã đề;
    option_maps[i][k] = phương án gốc tương ứng phương án k của câu thứ i. -1 = bỏ trống.
    """
    n = len(answers)
    order = question_order or list(range(n))
    out = [-1] * max(n, (max(order) + 1) if order else 0)
    for i, ans in enumerate(answers):
        if ans < 0:
            continue
        canon_q = order[i]
        canon_opt = option_maps[i][ans] if option_maps else ans
        out[canon_q] = canon_opt
    return out


def benjamini_hochberg(pvals: FloatArr) -> FloatArr:
    """q-value BH: q_(k) = min_{j≥k} p_(j)·m/j (đơn điệu)."""
    p = np.asarray(pvals, dtype=np.float64)
    m = len(p)
    if m == 0:
        return p
    order = np.argsort(p)
    ranked = p[order] * m / np.arange(1, m + 1)
    q_sorted = np.minimum.accumulate(ranked[::-1])[::-1]
    q = np.empty(m)
    q[order] = np.minimum(q_sorted, 1.0)
    return q


def _option_probs(onehot: FloatArr, answered: npt.NDArray[np.bool_], scores: FloatArr) -> FloatArr:
    """P[i, q, o]: đường cong phương án làm trơn kernel Gauss theo tổng điểm, leave-one-out.

    w_ij = exp(−½((s_i − s_j)/h)²), w_ii = 0;  P_i(o|q) = (Σ_j w_ij·1[a_jq = o] + α/O) / (Σ_j w_ij·1[j trả lời q] + α)
    """
    n, n_q, n_opt = onehot.shape
    sd = float(scores.std()) or 1.0
    h = max(1.1 * sd * n ** (-0.2), 0.5)
    w = np.exp(-0.5 * ((scores[:, None] - scores[None, :]) / h) ** 2)
    np.fill_diagonal(w, 0.0)
    alpha = 0.5  # làm trơn Laplace nhẹ
    num = (w @ onehot.reshape(n, -1)).reshape(n, n_q, n_opt) + alpha / n_opt
    den = (w @ answered.astype(np.float64))[:, :, None] + alpha
    out: FloatArr = num / den
    return out


def _pair_z(p_a: FloatArr, observed: FloatArr, n_q: int) -> FloatArr:
    """z = (O − E)/√Var với E = Σ_q p_q, Var = Σ_q p_q(1−p_q), p_q = Σ_o P_i P_j."""
    n = p_a.shape[0]
    flat = p_a.reshape(n, -1)
    expected = flat @ flat.T
    sq = np.zeros((n, n))
    for q in range(n_q):
        g = p_a[:, q, :] @ p_a[:, q, :].T
        sq += g * g
    return (observed - expected) / np.sqrt(np.maximum(expected - sq, 1e-9))


def analyze_collusion(
    candidate_ids: list[str],
    answers: IntArr,
    key: IntArr | None,
    n_options: int,
    *,
    alpha: float = 0.01,
    min_wrong_matches: int = 3,
    pair_mask: npt.NDArray[np.bool_] | None = None,
) -> CollusionResult:
    """answers: (n, Q) số nguyên 0..O-1, -1 = bỏ trống. pair_mask (n, n) giới hạn cặp cần xét."""
    ans = np.asarray(answers, dtype=np.int64)
    n, n_q = ans.shape
    answered = ans >= 0
    onehot = np.zeros((n, n_q, n_options), dtype=np.float64)
    rows, cols = np.where(answered)
    onehot[rows, cols, ans[rows, cols]] = 1.0
    wrong_opt = np.ones((n_q, n_options))
    if key is not None:
        key_arr = np.asarray(key, dtype=np.int64)
        correct = (ans == key_arr[None, :]) & answered
        scores = correct.sum(axis=1).astype(np.float64)
        wrong_opt[np.arange(n_q), key_arr] = 0.0
    else:
        scores = answered.sum(axis=1).astype(np.float64)
        wrong_opt[:] = 0.0
    probs = (
        _option_probs(onehot, answered, scores) * answered[:, :, None]
    )  # câu bỏ trống không đóng góp
    wrong = onehot * wrong_opt[None]
    probs_w = probs * wrong_opt[None]

    flat_oh, flat_p, flat_w = onehot.reshape(n, -1), probs.reshape(n, -1), wrong.reshape(n, -1)
    matches = flat_oh @ flat_oh.T
    wrong_m = flat_w @ flat_w.T
    expected = flat_p @ flat_p.T
    both = answered.astype(np.float64) @ answered.astype(np.float64).T
    omega = _pair_z(probs, matches, n_q)
    omega_w = _pair_z(probs_w, wrong_m, n_q) if key is not None else np.zeros((n, n))

    iu, ju = np.triu_indices(n, k=1)
    if pair_mask is not None:
        keep = pair_mask[iu, ju]
        iu, ju = iu[keep], ju[keep]
    om = omega[iu, ju]
    pvals = norm.sf(om)
    qvals = benjamini_hochberg(pvals)
    findings = [
        PairFinding(
            a=candidate_ids[i],
            b=candidate_ids[j],
            matches=int(matches[i, j]),
            wrong_matches=int(wrong_m[i, j]),
            both_answered=int(both[i, j]),
            expected=round(float(expected[i, j]), 3),
            omega=round(float(om[k]), 3),
            p_value=float(pvals[k]),
            q_value=float(qvals[k]),
            flagged=bool(qvals[k] <= alpha and wrong_m[i, j] >= min_wrong_matches),
            omega_wrong=round(float(omega_w[i, j]), 3),
        )
        for k, (i, j) in enumerate(zip(iu, ju, strict=True))
    ]
    findings.sort(key=lambda f: f.omega, reverse=True)
    return CollusionResult(
        findings=findings,
        n_candidates=n,
        n_questions=n_q,
        pairs_tested=len(findings),
        alpha=alpha,
        params={"min_wrong_matches": min_wrong_matches, "method": "omega-sym-kernel-np-irt"},
    )


def collusion_graph(flagged: list[PairFinding]) -> dict[str, Any]:
    """Đồ thị thông đồng: thành phần liên thông + cộng đồng Louvain → phát hiện "đường dây"."""
    g = nx.Graph()
    for f in flagged:
        g.add_edge(f.a, f.b, weight=f.omega)
    communities = (
        [sorted(c) for c in nx.community.louvain_communities(g, seed=0)]
        if g.number_of_edges()
        else []
    )
    return {
        "nodes": sorted(g.nodes),
        "edges": [{"a": u, "b": v, "omega": d["weight"]} for u, v, d in g.edges(data=True)],
        "components": [sorted(c) for c in nx.connected_components(g)],
        "communities": communities,
    }
