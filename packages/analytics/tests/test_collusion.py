import numpy as np
from argus_analytics import analyze_collusion, benjamini_hochberg, canonicalize, collusion_graph


def simulate(
    n: int = 200, n_q: int = 50, n_opt: int = 4, seed: int = 0
) -> tuple[np.ndarray, np.ndarray]:
    """Mô phỏng IRT 2PL đơn giản: năng lực θ ~ N(0,1), độ khó b ~ N(0,1); trả lời sai chọn ngẫu nhiên có thiên lệch."""
    rng = np.random.default_rng(seed)
    theta = rng.normal(size=n)
    b = rng.normal(size=n_q)
    a = rng.uniform(0.8, 2.0, size=n_q)
    key = rng.integers(0, n_opt, size=n_q)
    p_correct = 1 / (1 + np.exp(-a * (theta[:, None] - b[None, :])))
    distractor_w = rng.dirichlet(
        np.ones(n_opt - 1) * 2, size=n_q
    )  # phương án nhiễu "hấp dẫn" khác nhau
    ans = np.empty((n, n_q), dtype=np.int64)
    for q in range(n_q):
        others = [o for o in range(n_opt) if o != key[q]]
        for i in range(n):
            if rng.random() < p_correct[i, q]:
                ans[i, q] = key[q]
            else:
                ans[i, q] = rng.choice(others, p=distractor_w[q])
    return ans, key


def test_benjamini_hochberg_matches_definition() -> None:
    p = np.array([0.01, 0.04, 0.03, 0.2])
    q = benjamini_hochberg(p)
    assert np.allclose(q, [0.04, 0.0533333, 0.0533333, 0.2], atol=1e-6)


def _inject(ans: np.ndarray, source: int, copier: int, frac: float, seed: int) -> None:
    mask = np.random.default_rng(seed).random(ans.shape[1]) < frac
    ans[copier, mask] = ans[source, mask]


def _neighbor_mask(n: int, cols: int = 10) -> np.ndarray:
    """Giả lập phòng thi xếp theo lưới `cols` cột: chỉ kiểm định các cặp ngồi kề (8 hướng)."""
    r, c = np.divmod(np.arange(n), cols)
    return (np.abs(r[:, None] - r[None, :]) <= 1) & (np.abs(c[:, None] - c[None, :]) <= 1)


def test_injected_copier_ranks_first_among_all_pairs() -> None:
    for seed in (42, 1, 5):
        ans, key = simulate(seed=seed)
        _inject(ans, 10, 11, 0.6, seed=7)  # chép 60% số câu, kể cả câu sai
        res = analyze_collusion([f"TS{i:03d}" for i in range(len(ans))], ans, key, 4, alpha=0.01)
        top = res.findings[0]
        assert (top.a, top.b) == ("TS010", "TS011"), f"seed={seed}"
        assert res.pairs_tested == len(ans) * (len(ans) - 1) // 2


def test_spatial_prior_gives_power_to_flag_adjacent_copier() -> None:
    ans, key = simulate(seed=42)
    _inject(ans, 10, 11, 0.75, seed=7)  # 10 và 11 ngồi cạnh nhau trên lưới 10 cột
    ids = [f"TS{i:03d}" for i in range(len(ans))]
    res = analyze_collusion(ids, ans, key, 4, alpha=0.01, pair_mask=_neighbor_mask(len(ans)))
    assert ("TS010", "TS011") in {(f.a, f.b) for f in res.flagged}
    assert len(res.flagged) <= 2
    assert res.pairs_tested < 1000  # ~800 cặp kề nhau thay vì ~19.900 cặp


def test_independent_population_has_almost_no_flags() -> None:
    ans, key = simulate(n=150, seed=3)
    res = analyze_collusion([str(i) for i in range(150)], ans, key, 4, alpha=0.01)
    assert len(res.flagged) <= 2


def test_canonicalize_variant_mapping() -> None:
    # Mã đề đảo câu: câu 0 của mã đề = câu gốc 2; phương án đảo theo option_maps
    order = [2, 0, 1]
    maps = [[1, 0, 2, 3], [0, 1, 2, 3], [3, 2, 1, 0]]
    assert canonicalize([0, 1, -1], order, maps) == [1, -1, 1]
    assert canonicalize([2, 3], None, None) == [2, 3]


def test_graph_detects_ring() -> None:
    from argus_analytics.collusion import PairFinding

    def f(a: str, b: str) -> PairFinding:
        return PairFinding(a, b, 40, 10, 50, 20.0, 6.0, 1e-9, 1e-6, True)

    g = collusion_graph([f("A", "B"), f("B", "C"), f("X", "Y")])
    assert sorted(map(len, g["components"])) == [2, 3]
